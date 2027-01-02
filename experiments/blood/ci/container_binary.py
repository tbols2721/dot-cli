#!/usr/bin/python3
"""Trusted launcher on the CI VM. Compiler/binary never sees this script."""
import json
from pathlib import Path
import sys
import uuid
from bounded_process import run

here = Path(__file__).resolve().parent
cfg = json.loads((here / "runtime.json").read_text())
name = "blood-runtime-" + uuid.uuid4().hex
args = ["docker", "run", "--rm", "--name", name, "--pull", "never", "-i",
        "--network", "none", "--read-only", "--user", "65534:65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "32",
        "--memory", "128m", "--cpus", "1", "--log-driver", "none",
        "--mount", f"type=volume,src={cfg['volume']},dst=/out,readonly,volume-nocopy",
        "--workdir", "/tmp", "--env", "HOME=/tmp", cfg["image"], "/out/dot-cli", *sys.argv[1:]]
try:
    body = sys.stdin.buffer.read(65537)
    result = run(args, body=body, timeout=10, limit=4096)
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    sys.exit(result.returncode)
finally:
    # Only the unique name generated above, never a broad container cleanup.
    run(["docker", "rm", "-f", name], timeout=10, limit=4096)
