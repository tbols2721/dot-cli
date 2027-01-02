import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

CLI = Path(__file__).resolve().parents[1] / "dot-cli"


class ManualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.inbox = self.root / "inbox"
        self.call("init")
        self.body = b"Harmless synthetic request: add 8 and 13."
        self.answer = b"Fixture result: 21. No live assistant involved."

    def command(self, *args, inbox=None):
        return [sys.executable, str(CLI), "--json", "local", "--inbox",
                str(inbox or self.inbox), *args]

    def call(self, *args, body=b"", code=0, inbox=None):
        p = subprocess.run(self.command(*args, inbox=inbox), input=body,
                           capture_output=True, timeout=8)
        self.assertEqual(p.returncode, code, p.stderr)
        return json.loads(p.stderr if code == 1 else p.stdout)

    def draft(self):
        rec = self.call("draft", body=self.body)
        self.assertFalse(rec["remote_delivery"])
        self.assertFalse(rec["automatic_wake"])
        self.assertEqual(rec["preview"], self.body.decode())
        return rec["id"]

    def submitted(self):
        rid = self.draft()
        result = self.call("submit", rid, "--confirm", body=self.body)
        return rid, result["request_digest"]

    def answer_args(self, rid, digest):
        return "reply", rid, "--request-digest", digest, "--confirm"

    def path(self, rid, kind):
        return self.inbox / f"{rid}.{kind}.json"

    def edit(self, path, mutator):
        old = json.loads(path.read_bytes())
        mutator(old)
        path.write_text(json.dumps(old, ensure_ascii=True, sort_keys=True,
                                   separators=(",", ":")) + "\n", encoding="ascii")

    def test_actual_cli_round_trip_restart_and_duplicate(self):
        rid = self.draft()
        self.assertNotIn(self.body, self.path(rid, "draft").read_bytes())
        self.call("read", rid, code=1)
        self.call("reply", rid, "--request-digest", "0"*64, "--confirm", body=self.answer, code=1)
        a = self.call("submit", rid, "--confirm", body=self.body)
        b = self.call("submit", rid, "--confirm", body=self.body)
        self.assertEqual(a, b)
        digest = a["request_digest"]
        read = self.call("read", rid)
        self.assertEqual(read["request"], self.body.decode())
        self.assertEqual(read["request_digest"], digest)
        self.assertFalse(read["authenticated_reply"])
        self.assertEqual(self.call("follow", rid, "--seconds", "0", code=2)["state"], "awaiting_manual_reply")
        first = self.call(*self.answer_args(rid, digest), body=self.answer)
        repeat = self.call(*self.answer_args(rid, digest), body=self.answer)
        self.assertEqual(first, repeat)
        self.call(*self.answer_args(rid, digest), body=b"different", code=1)
        shown = self.call("show", rid)
        self.assertEqual(shown["reply"], self.answer.decode())
        self.assertEqual(shown, self.call("follow", rid))
        self.assertFalse(shown["authenticated_reply"])
        self.assertEqual(self.inbox.stat().st_mode & 0o777, 0o700)
        self.assertEqual(set(p.name for p in self.inbox.iterdir()),
                         {f"{rid}.{k}.json" for k in ("draft","request","reply")})
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in self.inbox.iterdir()))

    def test_explicit_review_and_denial(self):
        rid = self.draft()
        self.call("submit", rid, body=self.body, code=1)
        self.call("submit", rid, "--confirm", body=b"new body", code=1)
        self.assertFalse(self.path(rid, "request").exists())
        self.assertEqual(self.call("deny", rid)["state"], "denied")
        self.assertEqual(self.call("deny", rid)["state"], "denied")
        self.call("submit", rid, "--confirm", body=self.body, code=1)
        rid, digest = self.submitted()
        self.call("deny", rid, code=1)
        self.call("reply", rid, "--request-digest", digest, body=self.answer, code=1)
        self.call(*self.answer_args(rid, "0"*64), body=self.answer, code=1)
        self.assertFalse(self.path(rid, "reply").exists())

    def test_concurrent_submission_and_reply(self):
        rid = self.draft()
        def pair(args, body):
            jobs = [subprocess.Popen(self.command(*args), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
            values = []
            for job in jobs:
                out, err = job.communicate(body, timeout=8)
                self.assertEqual(job.returncode, 0, err)
                values.append(json.loads(out))
            self.assertEqual(*values)
            return values[0]
        result = pair(("submit", rid, "--confirm"), self.body)
        pair(self.answer_args(rid, result["request_digest"]), self.answer)
        self.assertEqual(self.call("show", rid)["reply"], self.answer.decode())

    def test_follow_later_reply_and_timeout(self):
        rid, digest = self.submitted()
        process = subprocess.Popen(self.command("follow", rid, "--seconds", "3"),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.call(*self.answer_args(rid, digest), body=self.answer)
        out, err = process.communicate(timeout=8)
        self.assertEqual(process.returncode, 0, err)
        self.assertEqual(json.loads(out)["reply"], self.answer.decode())
        for timeout in ("-1", "61"):
            self.call("follow", rid, "--seconds", timeout, code=1)

    def test_tampered_draft_byte_count_must_not_publish_request(self):
        for delta in (-1, 1):
            rid = self.draft()
            draft = self.path(rid, "draft")
            self.edit(draft, lambda x: x.update(bytes=x["bytes"] + delta))
            saved = draft.read_bytes()
            self.call("submit", rid, "--confirm", body=self.body, code=1)
            self.assertFalse(self.path(rid, "request").exists())
            self.assertEqual(draft.read_bytes(), saved)

    def test_corrupt_request_and_response(self):
        rid, digest = self.submitted()
        self.edit(self.path(rid,"request"), lambda x: x.update(body="changed"))
        self.call("read", rid, code=1)
        self.call(*self.answer_args(rid, digest), body=self.answer, code=1)
        rid, digest = self.submitted()
        self.call(*self.answer_args(rid,digest), body=self.answer)
        self.edit(self.path(rid,"reply"),lambda x:x.update(request_digest="0"*64))
        self.call("show",rid,code=1)
        rid, digest = self.submitted()
        self.call(*self.answer_args(rid,digest), body=self.answer)
        self.edit(self.path(rid,"reply"),lambda x:x.update(body="modified"))
        self.call("follow",rid,"--seconds","0",code=1)

    def test_unsupported_and_malformed_envelopes(self):
        for body in (b"null\n", b"{}\n", b'{"schema":1,"schema":2}\n',
                     b'{"unknown":1}\n', b"\xff", b"[]\n", b" "*400000):
            rid, _ = self.submitted()
            self.path(rid,"reply").write_bytes(body)
            self.call("show",rid,code=1)
        for mutator in (lambda x:x.update(schema=True), lambda x:x.update(schema=2),
                        lambda x:x.update(id=str(uuid.uuid4())), lambda x:x.update(extra="unexpected")):
            rid, _ = self.submitted()
            self.edit(self.path(rid,"request"),mutator)
            self.call("read",rid,code=1)
        self.call("show","../outside",code=1)

    def test_symlink_hardlink_fifo_and_modes(self):
        target = self.root / "target"
        target.write_bytes(b"untouched")
        target.chmod(0o600)
        for install in (lambda p:p.symlink_to(target), lambda p:os.link(target,p),
                        lambda p:os.mkfifo(p,0o600)):
            rid, _ = self.submitted()
            install(self.path(rid,"reply"))
            self.call("show",rid,code=1)
        rid, _ = self.submitted()
        self.path(rid,"request").chmod(0o644)
        self.call("read",rid,code=1)
        self.assertEqual(target.read_bytes(),b"untouched")

    def test_unsafe_ancestor_and_git_scope(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        alias = self.root / "alias"
        alias.symlink_to(outside,target_is_directory=True)
        self.call("init",inbox=alias/"inbox",code=1)
        self.assertFalse((outside/"inbox").exists())
        outside.chmod(0o777)
        self.call("init",inbox=outside/"inbox",code=1)
        outside.chmod(0o700)
        (outside/".git").touch()
        self.call("init",inbox=outside/"inbox",code=1)
        self.call("init",inbox=str(outside)+"/../new",code=1)
        self.inbox.chmod(0o755)
        self.call("draft",body=self.body,code=1)

    def test_bounds_terminal_and_no_mock_state(self):
        for data in (b"", b"x"*65537, b"\xff"):
            self.call("draft",body=data,code=1)
        full = b"\x00"*65536
        rid = self.call("draft",body=full)["id"]
        rec = self.call("submit",rid,"--confirm",body=full)
        self.assertEqual(self.call("read",rid)["request"],full.decode())
        data = b"\x1b]52;fake\x07\nsecond"
        p = subprocess.run(self.command(*self.answer_args(rid,rec["request_digest"])),
                           input=data,capture_output=True,timeout=8)
        self.assertEqual(p.returncode,0,p.stderr)
        p = subprocess.run(self.command("show",rid),capture_output=True,timeout=8)
        self.assertNotIn(b"\x1b",p.stdout)
        self.assertEqual(json.loads(p.stdout)["reply"],data.decode())
