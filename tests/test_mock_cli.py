import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "dot-cli"


class MockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.root), PYTHONDONTWRITEBYTECODE="1")

    def call(self, *args, body=b"", success=True):
        result = subprocess.run([sys.executable, str(CLI), "--json", *args], input=body,
                                env=self.env, capture_output=True, timeout=10)
        self.assertEqual(result.returncode == 0, success, result.stderr.decode())
        return json.loads(result.stdout if success else result.stderr)

    def draft(self, body=b"synthetic request"):
        return self.call("draft", body=body)

    def test_restart_and_idempotence(self):
        draft = self.draft()
        rid = draft["id"]
        self.assertEqual(self.call("show", rid)["state"], "draft")
        one = self.call("send", rid, "--confirm", body=b"synthetic request")
        two = self.call("send", rid, "--confirm", body=b"synthetic request")
        self.assertEqual(one, two)
        self.assertEqual(one["state"], "mock_sent")
        self.assertFalse(one["remote_delivery"])
        self.assertEqual(self.call("tasks")["requests"], [one])

    def test_concurrent_send_single_receipt(self):
        rid = self.draft()["id"]
        cmd = [sys.executable, str(CLI), "--json", "send", rid, "--confirm"]
        calls = [subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=self.env) for _ in range(2)]
        results = []
        for child in calls:
            out, err = child.communicate(b"synthetic request", timeout=10)
            self.assertEqual(child.returncode, 0, err)
            results.append(json.loads(out))
        self.assertEqual(results[0], results[1])

    def test_denial_and_changed_body(self):
        rid = self.draft()["id"]
        self.call("send", rid, body=b"synthetic request", success=False)
        self.call("send", rid, "--confirm", body=b"modified", success=False)
        self.assertEqual(self.call("show", rid)["state"], "draft")
        self.assertEqual(self.call("deny", rid)["state"], "denied")
        self.call("send", rid, "--confirm", body=b"synthetic request", success=False)

    def test_rollback_after_process_crash(self):
        rid = self.draft()["id"]
        db = self.root / "dot-cli/requests.sqlite3"
        crashed = subprocess.run([sys.executable, "-c",
                        "import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);"
                        "c.execute('BEGIN IMMEDIATE');"
                        "c.execute(\"UPDATE requests SET state='mock_sent',receipt='synthetic-receipt'\");os._exit(9)",
                        str(db)], check=False, timeout=10)
        self.assertEqual(crashed.returncode, 9)
        self.assertEqual(self.call("show", rid)["state"], "draft")
        self.assertEqual(self.call("send", rid, "--confirm", body=b"synthetic request")["state"], "mock_sent")

    def test_metadata_only_and_terminal_escape(self):
        b = b"synthetic-private-body\x1b]52;clipboard\x07\n"
        d = self.draft(b)
        self.assertNotIn("\x1b", d["preview"])
        self.assertIn("\\u001b", d["preview"])
        self.assertNotEqual(self.draft(b"\\u001b")["preview"], self.draft(b"\x1b")["preview"])
        db = self.root / "dot-cli/requests.sqlite3"
        self.assertNotIn(b"synthetic-private-body", db.read_bytes())
        self.assertEqual(db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(db.parent.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("preview", self.call("show", d["id"]))
        self.assertNotIn("digest", self.call("show", d["id"]))

    def test_bounded_utf8(self):
        for data in (b"", b"a" * 65537, b"\xff"):
            self.call("draft", body=data, success=False)
        self.assertEqual(self.call("tasks")["requests"], [])

    def test_insecure_dir_and_symlink_db(self):
        path = self.root / "dot-cli"
        path.mkdir(mode=0o755)
        self.call("tasks", success=False)
        path.chmod(0o700)
        other = self.root / "outside"
        other.write_text("untouched")
        (path / "requests.sqlite3").symlink_to(other)
        self.call("tasks", success=False)
        self.assertEqual(other.read_text(), "untouched")

    def test_repository_state_rejected(self):
        (self.root / ".git").mkdir()
        self.call("tasks", success=False)
        self.assertFalse((self.root / "dot-cli").exists())
