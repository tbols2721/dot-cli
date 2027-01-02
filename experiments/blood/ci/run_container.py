"""Trusted host orchestrator. No Blood process runs on the VM itself."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid
from bounded_process import run

here = Path(__file__).resolve().parent
repo = here.parents[2]
archive, arch, digest = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
suffix = uuid.uuid4().hex
runtime = "blood-runtime:" + suffix
compiler = "blood-compiler:" + suffix
volume = "blood-output-" + suffix
anchor = "blood-holder-" + suffix
comp = "blood-build-" + suffix
validator = "blood-validate-" + suffix
common = ["--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL",
          "--security-opt", "no-new-privileges", "--user", "65534:65534", "--log-driver", "none"]

def run_checked(args, timeout=120, limit=1024*1024):
    result = run(args, timeout=timeout, limit=limit)
    if result.returncode:
        # Render bounded data, not terminal control sequences.
        print(repr(result.stdout[-8192:]), repr(result.stderr[-8192:]))
        raise RuntimeError("Isolated command failed")
    return result.stdout

with tempfile.TemporaryDirectory(prefix="blood-reviewed-") as temp:
    work = Path(temp)
    srcctx = work / "compile"
    trustedctx = work / "runtime"
    srcctx.mkdir()
    trustedctx.mkdir()
    try:
        shutil.copyfile(here / "runtime.Dockerfile", trustedctx / "Dockerfile")
        shutil.copyfile(here / "validate_binary.py", trustedctx / "validate_binary.py")
        run_checked(["docker", "build", "--pull", "-t", runtime, str(trustedctx)], timeout=240)
        run_checked([sys.executable, "-I", str(here / "extract.py"), str(archive),
                     str(srcctx / "toolchain"), digest], timeout=120)
        for path in (srcctx / "toolchain").rglob("*"):
            path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
        (srcctx / "toolchain").chmod(0o755)
        shutil.copytree(here.parent / "src", srcctx / "project")
        shutil.copyfile(here / "compiler.Dockerfile", srcctx / "Dockerfile")
        run_checked(["docker", "build", "--network", "none", "--build-arg", "RUNTIME_IMAGE="+runtime,
                     "-t", compiler, str(srcctx)], timeout=180)
        # Bounded in-memory shared named volume, no bind mounts. A trusted
        # holder keeps the tmpfs mount alive until all verification is done.
        run_checked(["docker", "volume", "create", "--driver", "local", "--opt", "type=tmpfs",
                     "--opt", "device=tmpfs", "--opt", "o=size=128m,uid=65534,gid=65534,mode=0700,nodev,nosuid", volume])
        readonly = f"type=volume,src={volume},dst=/out,readonly,volume-nocopy"
        writable = f"type=volume,src={volume},dst=/out,volume-nocopy"
        run_checked(["docker", "run", "-d", "--name", anchor, *common, "--memory", "32m",
                     "--pids-limit", "8", "--mount", readonly, runtime, "/bin/sleep", "900"])
        build_script = r"""
set -eu
ulimit -c 0
ulimit -f 131072
b=/toolchain/blood
v=$($b --version)
printf '%s\n' "$v"
[[ "$v" =~ (^|[[:space:]])0\.0\.19($|[[:space:]]) ]]
"$b" --db /tmp/store check
"$b" --db /tmp/store test
"$b" --db /tmp/store lint
"$b" --db /tmp/store build dotcli.main -o /out/dot-cli
"""
        log = run_checked(["docker", "run", "--name", comp, *common, "--memory", "4g", "--cpus", "2",
                           "--pids-limit", "128", "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777",
                           "--env", "HOME=/tmp", "--mount", writable, compiler, "/bin/bash", "-c", build_script],
                          timeout=360, limit=1024*1024)
        print("Compiler bounded output:", repr(log[-8192:]))
        # Compiler container stopped and removed BEFORE inspecting/running
        # output; trusted validators and runtime get only read-only volume.
        run_checked(["docker", "rm", comp])
        digest_out = run_checked(["docker", "run", "--name", validator, *common, "--memory", "128m",
                                  "--pids-limit", "16", "--mount", readonly, runtime, "/usr/bin/python3", "-I",
                                  "/usr/local/bin/validate-blood-binary.py", arch])
        if len(digest_out.strip()) != 64 or any(c not in b"0123456789abcdef" for c in digest_out.strip()):
            raise ValueError("Invalid trusted validator digest")
        print("Validated native binary SHA-256:", digest_out.decode("ascii").strip())
        run_checked(["docker", "rm", validator])
        # Harness lives on trusted VM, never inside compiler or binary image.
        wrapper = work / "container_binary.py"
        shutil.copyfile(here / "container_binary.py", wrapper)
        wrapper.chmod(0o700)
        shutil.copyfile(here / "bounded_process.py", work / "bounded_process.py")
        (work / "runtime.json").write_text(json.dumps({"volume": volume, "image": runtime}))
        for args in ([sys.executable, "-B", str(here.parent / "tests/test_experimental.py"), str(wrapper)],
                     [sys.executable, "-B", str(here.parent / "tests/test_model.py"), str(repo), "--binary", str(wrapper)]):
            print(run_checked(args, timeout=300).decode("utf8"))
    finally:
        for name in (validator, comp, anchor):
            run(["docker", "rm", "-f", name], timeout=15, limit=4096)
        run(["docker", "volume", "rm", volume], timeout=15, limit=4096)
        # Local VM tags only, no image push or artifact upload.
        run(["docker", "image", "rm", compiler, runtime], timeout=30, limit=4096)
