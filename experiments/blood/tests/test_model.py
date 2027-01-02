"""Compare native Blood finite synthetic model to actual reference CLI.
This is not filesystem, crypto, or complete cross-language conformance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


from strict_output import strict_json

BODY = b"synthetic request"
REPLY = b"synthetic reply"
SALT = bytes.fromhex("00112233445566778899aabbccddeeff")
assert hashlib.sha256(SALT + BODY).hexdigest() == "1a86562275926630cf775ecaa26e52f429f146ee9573acff9cf61cea339bd2cd"
CASES = {
    "submit": ("draft", True, "awaiting_manual_reply"),
    "submit-no-confirm": ("draft", False, "draft"),
    "submit-changed-body": ("draft", False, "draft"),
    "deny": ("draft", True, "denied"),
    "submit-denied": ("denied", False, "denied"),
    "deny-submitted": ("awaiting_manual_reply", False, "awaiting_manual_reply"),
    "reply": ("awaiting_manual_reply", True, "reply_available"),
    "reply-no-request": ("draft", False, "draft"),
    "reply-no-confirm": ("awaiting_manual_reply", False, "awaiting_manual_reply"),
    "reply-duplicate": ("reply_available", True, "reply_available"),
    "reply-conflict": ("reply_available", False, "reply_available"),
    "reply-empty": ("awaiting_manual_reply", False, "awaiting_manual_reply"),
    "reply-max": ("awaiting_manual_reply", True, "reply_available"),
    "reply-oversize": ("awaiting_manual_reply", False, "awaiting_manual_reply"),
    "follow": ("awaiting_manual_reply", True, "awaiting_manual_reply"),
    "reply-wrong-digest": ("awaiting_manual_reply", False, "awaiting_manual_reply"),
    "invalid-id": ("draft", False, "draft"),
}
FLAGS = {"remote_delivery": False, "automatic_wake": False, "authenticated_reply": False}


def run_case(reference, case, initial):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        inbox = root / "inbox"
        env = {"PATH": "/usr/bin:/bin", "HOME": temp, "LC_ALL": "C.UTF-8",
               "PYTHONDONTWRITEBYTECODE": "1"}
        def invoke(args, body=b""):
            return subprocess.run([sys.executable, "-B", "-m", "dot_cli", "--json", "local",
                                   "--inbox", str(inbox), *args],
                                  cwd=reference, env=env, input=body,
                                  capture_output=True, timeout=10, check=False)
        def success(args, body=b""):
            result = invoke(args, body)
            assert result.returncode == 0, (args, result.stderr.decode())
            return strict_json(result.stdout)
        success(["init"])
        rid = success(["draft"], BODY)["id"]
        dig = success(["show", rid])["request_digest"]
        if initial == "denied":
            success(["deny", rid])
        if initial in ("awaiting_manual_reply", "reply_available"):
            success(["submit", rid, "--confirm"], BODY)
        if initial == "reply_available":
            success(["reply", rid, "--request-digest", dig, "--confirm"], REPLY)
        if case.startswith("submit") or case == "invalid-id":
            args = ["submit", rid if case != "invalid-id" else "01234567-89ab-3def-8123-0123456789ab"]
            if case != "submit-no-confirm":
                args.append("--confirm")
            result = invoke(args, b"modified request!" if case == "submit-changed-body" else BODY)
        elif case.startswith("deny"):
            result = invoke(["deny", rid])
        elif case.startswith("reply"):
            args = ["reply", rid, "--request-digest", "0"*64 if case == "reply-wrong-digest" else dig]
            if case != "reply-no-confirm":
                args.append("--confirm")
            body = {"reply-conflict": b"different reply", "reply-empty": b"",
                    "reply-max": b"x"*65536, "reply-oversize": b"x"*65537}.get(case, REPLY)
            result = invoke(args, body)
        else:
            assert case == "follow"
            result = invoke(["follow", rid, "--seconds", "0"])
            assert result.returncode == 2
        assert result.returncode in (0, 1, 2)
        actual = success(["show", rid])
        assert all(actual[k] is v for k, v in FLAGS.items())
        return (result.returncode in (0, 2), actual["state"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    ref = args.reference.resolve(strict=True)
    binary = args.binary.resolve(strict=True) if args.binary else None
    for case, (initial, accepted, state) in CASES.items():
        expected = run_case(ref, case, initial)
        assert expected == (accepted, state), (case, expected, accepted, state)
        if binary:
            with tempfile.TemporaryDirectory() as temp:
                result = subprocess.run([str(binary), "--json", "experiment", case],
                                        cwd=temp, env={"PATH": "/usr/bin:/bin", "HOME": temp, "LC_ALL": "C"},
                                        capture_output=True, timeout=25, check=False)
                assert result.returncode == 0 and not result.stderr, (case, result.stderr)
                assert len(result.stdout) <= 1024
                assert strict_json(result.stdout) == {
                    "schema": 1, "experiment": "synthetic-in-memory",
                    "accepted": accepted, "state": state, **FLAGS,
                }, case
                assert not list(Path(temp).iterdir())
    if binary:
        print(f"{len(CASES)} native synthetic transition cases match actual Python reference; no file/digest parity.")
    else:
        print(f"{len(CASES)} actual Python reference witnesses pass; Blood not run.")


if __name__ == "__main__":
    main()
