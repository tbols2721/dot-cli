"""Test an actual Blood binary, not a substitute implementation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


from strict_output import strict_json

binary = str(Path(sys.argv[1]).resolve(strict=True))
capabilities = {
    "schema": 1, "mock": False, "local_manual": False,
    "local_manual_requires_connected_computer_and_explicit_chat": True,
    "direct_dot_api": False, "automatic_wake": False, "email_transport": False,
    "codex_transport": False, "account_history_import": False,
}
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    inbox = root / "inbox"
    env = {"PATH": "/usr/bin:/bin", "HOME": temp, "LC_ALL": "C"}
    def run(args, body=b""):
        return subprocess.run([binary, *args], cwd=root, env=env, input=body,
                              capture_output=True, timeout=25, check=False)
    result = run(["--json", "capabilities"])
    assert result.returncode == 0 and not result.stderr
    assert strict_json(result.stdout) == capabilities
    # Reject every reference local operation; no input body must be echoed or
    # file opened/created even when given hostile-looking path components.
    ident = "01234567-89ab-4def-8123-0123456789ab"
    for suffix in [
        ["init"], ["draft"], ["submit", ident, "--confirm"], ["deny", ident],
        ["read", ident], ["reply", ident, "--request-digest", "0" * 64, "--confirm"],
        ["show", ident], ["follow", ident, "--seconds", "0"],
        ["follow", ident, "--seconds", "60"], ["unknown"],
    ]:
        for path in (str(inbox), str(root / ".." / "not-an-inbox")):
            result = run(["--json", "local", "--inbox", path, *suffix], b"synthetic-secret-body")
            assert result.returncode == 1 and not result.stdout
            assert strict_json(result.stderr) == {
                "error": "Blood experiment does not implement local handoff. Nothing written.",
                "transport": "local-manual",
            }
            assert b"synthetic-secret-body" not in result.stderr
            assert not inbox.exists()
    for args in ([], ["capabilities"], ["--json", "capabilities", "extra"], ["--json", "status"]):
        result = run(args)
        assert result.returncode == 1 and not result.stdout
        assert strict_json(result.stderr)["error"].startswith("Unsupported experimental command.")
    assert list(root.iterdir()) == [], "Unexpected state file"
print("Blood experimental capabilities/refusal only: actual binary checks passed; full conformance unsupported.")
