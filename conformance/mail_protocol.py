#!/usr/bin/env python3
"""Cross-client synthetic selected-mail contract. No mailbox or delivery."""
import argparse
import base64
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
import uuid

REF = CAND = None
OWNER = "sender@example.invalid"
DOT = "recipient@example.invalid"
BODY = "Synthetic review: café, π, 😀.\nTwo plus three?"
REPLY = "Synthetic answer: five.\nNo live exchange."
ACTUAL = "<provider-rewritten-32@example.invalid>"
REPLY_ID = "<reply-66@example.invalid>"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def unique_pairs(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError("duplicate JSON field")
        result[k] = v
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))


def wire(fields, raw):
    return b"\r\n".join(k.encode("ascii") + b": " + v.encode("ascii")
                          for k, v in fields) + b"\r\n\r\n" + raw


def selected(prepared, *, sent=False, text=None, overrides=None, extra=(), cte="base64"):
    fields = {"From": OWNER if sent else "Dot <" + DOT + ">",
              "To": DOT if sent else OWNER,
              "Subject": prepared["subject"] if sent else "Re: " + prepared["subject"],
              "Message-ID": ACTUAL if sent else REPLY_ID,
              "MIME-Version": "1.0", "Content-Type": "text/plain; charset=UTF-8",
              "Content-Transfer-Encoding": cte}
    if not sent:
        fields["In-Reply-To"] = prepared["message_id"]
    fields.update(overrides or {})
    content = (BODY if sent else REPLY) if text is None else text
    payload = content.encode("utf-8")
    if cte == "base64":
        payload = base64.encodebytes(payload).replace(b"\n", b"\r\n")
    return wire([(k, v) for k, v in fields.items() if v is not None] + list(extra), payload)


class MailContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dot-cli-mail-contract-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.box = self.root / "outbox"
        self.call(REF, "init")

    def run_cli(self, impl, *args, body=b"", code=0, outbox=None, raw=False):
        cmd = [str(impl), *([] if raw else ["--json"]), "mail", "--outbox",
               str(self.box if outbox is None else outbox), *args]
        result = subprocess.run(cmd, input=body, capture_output=True,
                                timeout=10, cwd=self.root,
                                env={"PATH": "/usr/bin:/bin", "HOME": str(self.root),
                                     "XDG_STATE_HOME": str(self.root), "LC_ALL": "C.UTF-8",
                                     "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(result.returncode, code, result.stderr[:160])
        if raw and code == 0:
            self.assertEqual(result.stderr, b"")
            return result.stdout
        stream = result.stderr if code == 1 else result.stdout
        # JSON ASCII may contain escapes, but stdout/stderr must not contain
        # raw control bytes other than a final newline, nor diagnostic body.
        self.assertTrue(stream.isascii())
        self.assertTrue(all(32 <= x <= 126 for x in stream.rstrip(b"\n")))
        value = decode(stream)
        self.assertEqual(value["transport"], "mail-draft-import")
        if code == 1:
            self.assertEqual(result.stdout, b"")
            self.assertIsInstance(value["error"], str)
            self.assertNotIn("Synthetic review", value["error"])
            self.assertNotIn("Synthetic answer", value["error"])
        else:
            self.assertEqual(result.stderr, b"")
            self.assertIs(type(value["schema"]), int)
            self.assertEqual(value["schema"], 1)
            for key in ("remote_delivery", "automatic_wake", "authenticated_reply"):
                self.assertIs(value[key], False)
        return value

    call = run_cli

    def path(self, rid, kind):
        return self.box / (rid + ".mail-" + kind + ".json")

    def inventory(self):
        result = {}
        for path in self.box.iterdir():
            m = path.lstat()
            self.assertTrue(stat.S_ISREG(m.st_mode))
            self.assertEqual((m.st_uid, stat.S_IMODE(m.st_mode), m.st_nlink),
                             (os.getuid(), 0o600, 1))
            result[path.name] = (m.st_ino, m.st_mtime_ns, m.st_ctime_ns, path.read_bytes())
        return result

    def record(self, rid, kind, fields):
        raw = self.path(rid, kind).read_bytes()
        expected = {"schema": 1, "id": rid, "kind": "mail-" + kind, **fields}
        self.assertEqual(raw, encode(expected))
        return expected

    def draft(self, creator=None, body=BODY):
        creator = REF if creator is None else creator
        d = self.call(creator, "draft", "--from", OWNER, "--to", DOT, body=body.encode())
        rid = d["id"]
        self.assertEqual(str(uuid.UUID(rid)), rid)
        self.assertEqual(uuid.UUID(rid).version, 4)
        item = decode(self.path(rid, "draft").read_bytes())
        self.assertEqual(len(bytes.fromhex(item["salt"])), 16)
        review = {"id": rid, "from": OWNER, "to": DOT, "date": item["date"], "body": body}
        expected = digest(bytes.fromhex(item["salt"]) + encode(review))
        self.assertEqual(d["request_digest"], expected)
        self.record(rid, "draft", {"from": OWNER, "to": DOT, "date": item["date"],
                    "salt": item["salt"], "digest": expected, "bytes": len(body.encode())})
        self.assertEqual(d["subject"], "Dot CLI request " + rid)
        self.assertEqual(d["message_id"], "<" + rid + "@dot-cli.invalid>")
        self.assertEqual(d["preview"], body)
        self.assertNotIn(body.encode(), self.path(rid, "draft").read_bytes())
        return d

    def prepare(self, d, impl=None, body=BODY):
        impl = CAND if impl is None else impl
        rid = d["id"]
        p = self.call(impl, "prepare", rid, "--request-digest", d["request_digest"],
                      "--confirm", body=body.encode())
        draft = decode(self.path(rid, "draft").read_bytes())
        # Independent exact byte oracle: known field set/order and MIME encoding.
        # No candidate's email parser or record encoder is imported.
        raw = wire([("From", OWNER), ("To", DOT), ("Subject", d["subject"]),
                    ("Date", draft["date"]), ("Message-ID", d["message_id"]),
                    ("MIME-Version", "1.0"), ("Content-Type", 'text/plain; charset="utf-8"'),
                    ("Content-Transfer-Encoding", "base64")],
                   base64.encodebytes(body.replace("\r\n", "\n").replace("\n", "\r\n").encode())
                   .replace(b"\n", b"\r\n"))
        self.assertEqual(p["state"], "prepared_not_sent")
        self.assertEqual(p["message_digest"], digest(raw))
        self.record(rid, "prepared", {"request_digest": d["request_digest"],
                     "body": body, "message_digest": digest(raw)})
        self.assertEqual(self.call(impl, "export", rid, "--confirm", raw=True), raw)
        return p

    def bind(self, p, raw, inspect=None, commit=None):
        inspect = REF if inspect is None else inspect
        commit = CAND if commit is None else commit
        rid = p["id"]
        before = self.inventory()
        preview = self.call(inspect, "inspect-sent", rid, body=raw)
        self.assertEqual(self.inventory(), before)
        self.assertEqual(preview["source_digest"], digest(raw))
        self.assertEqual(preview["message_id"], ACTUAL)
        self.assertEqual(preview["preview"], BODY)
        result = self.call(commit, "bind-sent", rid, "--source-digest", digest(raw),
                           "--confirm", body=raw)
        self.assertEqual(result["state"], "selected_sent_bound")
        self.record(rid, "sent-binding", {"request_digest": p["request_digest"],
                    "message_id": ACTUAL, "source_digest": digest(raw),
                    "body_digest": digest(BODY.encode())})
        return result

    def reply(self, p, raw, inspect=None, commit=None):
        inspect = REF if inspect is None else inspect
        commit = CAND if commit is None else commit
        rid = p["id"]
        before = self.inventory()
        preview = self.call(inspect, "inspect-reply", rid, body=raw)
        self.assertEqual(self.inventory(), before)
        self.assertEqual(preview["source_digest"], digest(raw))
        self.assertEqual(preview["preview"], REPLY)
        self.assertEqual(preview["request_message_id"], p["message_id"])
        result = self.call(commit, "import-reply", rid, "--source-digest", digest(raw),
                           "--confirm", body=raw)
        expected = {"request_digest": p["request_digest"], "source_digest": digest(raw),
                    "body_digest": digest(REPLY.encode()), "message_id": REPLY_ID, "body": REPLY}
        if p["message_id"] == ACTUAL:
            expected["request_message_id"] = ACTUAL
        self.record(rid, "reply", expected)
        self.assertEqual(result["state"], "reply_imported")
        self.assertEqual(result["reply"], REPLY)
        return result

    def test_capabilities_no_delivery(self):
        for impl in (REF, CAND):
            caps = self.call(impl, "capabilities")
            for k in ("prepare_rfc5322", "selected_reply_import", "selected_sent_binding"):
                self.assertIs(caps[k], True)
            for k in ("email_transport", "mailbox_access", "automatic_send", "direct_dot_api",
                      "mail_client_invocation"):
                self.assertIs(caps[k], False)
        m = self.box.stat()
        self.assertEqual((m.st_uid, stat.S_IMODE(m.st_mode)), (os.getuid(), 0o700))
        self.assertEqual(self.inventory(), {})

    def test_two_way_provider_binding_and_exact_reply(self):
        for writer, reader in ((REF, CAND), (CAND, REF)):
            prior = set(self.inventory())
            p = self.prepare(self.draft(writer), reader)
            rid = p["id"]
            self.assertEqual(self.call(writer, "compose", rid)["body"], BODY)
            self.assertEqual(self.call(reader, "follow", rid, "--seconds", "0", code=2)["state"],
                             "prepared_not_sent")
            raw = selected(p, sent=True, text=BODY + "\n")
            bound = self.bind(p, raw, writer, reader)
            before = self.inventory()
            self.assertEqual(self.call(writer, "bind-sent", rid, "--source-digest", digest(raw),
                                      "--confirm", body=raw), bound)
            self.assertEqual(self.inventory(), before)
            self.call(reader, "inspect-reply", rid, body=selected(p), code=1)
            final = self.reply(bound, selected(bound), reader, writer)
            self.assertEqual(self.call(reader, "follow", rid, "--seconds", "0"), final)
            self.assertEqual(set(self.inventory()) - prior,
                {self.path(rid, k).name for k in ("draft", "prepared", "sent-binding", "reply")})

    def test_unbound_reply_never_permits_later_binding(self):
        for writer, reader in ((REF, CAND), (CAND, REF)):
            p = self.prepare(self.draft(writer), reader)
            self.reply(p, selected(p), writer, reader)
            before = self.inventory()
            self.call(writer, "bind-sent", p["id"], "--source-digest", digest(selected(p, sent=True)),
                      "--confirm", body=selected(p, sent=True), code=1)
            self.assertEqual(before, self.inventory())

    def test_review_denial_and_digest_consent(self):
        for writer, reader in ((REF, CAND), (CAND, REF)):
            d = self.draft(writer); rid = d["id"]
            before = self.inventory()
            for args, body in (((), BODY), (("--confirm",), "other body")):
                self.call(reader, "prepare", rid, "--request-digest", d["request_digest"],
                          *args, body=body.encode(), code=1)
            self.assertEqual(self.inventory(), before)
            self.assertEqual(self.call(reader, "deny", rid)["state"], "denied")
            self.record(rid, "denied", {"request_digest": d["request_digest"]})
            before = self.inventory()
            self.call(writer, "prepare", rid, "--request-digest", d["request_digest"],
                      "--confirm", body=BODY.encode(), code=1)
            self.assertEqual(self.inventory(), before)

    def test_selected_sent_negative_inputs(self):
        p = self.prepare(self.draft()); rid = p["id"]
        plain = selected(p, sent=True)
        bad = [selected(p, sent=True, text=BODY+" altered"),
               selected(p, sent=True, text=BODY+"\n\n"),
               selected(p, sent=True, overrides={"To":"other@example.invalid"}),
               selected(p, sent=True, overrides={"Subject":"wrong"}),
               selected(p, sent=True, overrides={"Cc":"third@example.invalid"}),
               selected(p, sent=True, overrides={"Reply-To":"third@example.invalid"}),
               selected(p, sent=True, overrides={"Message-ID":"<other@dot-cli.invalid>"}),
               selected(p, sent=True, overrides={"Content-Type":"text/html"}),
               selected(p, sent=True, extra=(("Subject",p["subject"]),)),
               selected(p, sent=True, extra=(("References",ACTUAL),)),
               selected(p, sent=True, extra=(("Content-Disposition","attachment"),)),
               b"x"*262145, b"", b"From: "+b"x"*17000+b"\n\nbody"]
        before = self.inventory()
        for impl in (REF, CAND):
            for raw in bad:
                self.call(impl, "inspect-sent", rid, body=raw, code=1)
                self.assertEqual(self.inventory(), before)
            self.call(impl, "bind-sent", rid, "--source-digest", digest(plain), body=plain, code=1)
            self.call(impl, "bind-sent", rid, "--source-digest", "0"*64,
                      "--confirm", body=plain, code=1)
        self.assertEqual(self.inventory(), before)

    def test_reply_correlation_and_no_replacement(self):
        p = self.prepare(self.draft()); rid = p["id"]
        raw = selected(p, sent=True)
        bound = self.bind(p, raw)
        before = self.inventory()
        for impl in (REF, CAND):
            for bad in (selected(p), selected(bound, overrides={"From": OWNER}),
                        selected(bound, overrides={"To":"other@example.invalid"}),
                        selected(bound, overrides={"Subject":"Re: irrelevant"}),
                        selected(bound, overrides={"In-Reply-To":None}),
                        selected(bound, overrides={"Message-ID":ACTUAL}),
                        selected(bound, extra=(("In-Reply-To",ACTUAL),)),
                        selected(bound, overrides={"Content-Type":"application/octet-stream"})):
                self.call(impl, "inspect-reply", rid, body=bad, code=1)
            alternative = selected(p, sent=True, overrides={"Message-ID":"<different@example.invalid>"})
            self.call(impl, "bind-sent", rid, "--source-digest", digest(alternative),
                      "--confirm", body=alternative, code=1)
            valid = selected(bound)
            self.call(impl, "import-reply", rid, "--source-digest", digest(valid), body=valid, code=1)
            self.call(impl, "import-reply", rid, "--source-digest", "0"*64,
                      "--confirm", body=valid, code=1)
        self.assertEqual(self.inventory(), before)
        result = self.reply(bound, selected(bound))
        before = self.inventory()
        for impl in (REF,CAND):
            self.assertEqual(self.call(impl, "import-reply", rid,
                             "--source-digest", digest(selected(bound)), "--confirm",
                             body=selected(bound)), result)
            changed = selected(bound, text="Different reply")
            self.call(impl, "import-reply", rid, "--source-digest", digest(changed),
                      "--confirm", body=changed, code=1)
        self.assertEqual(self.inventory(), before)

    def test_bounds_and_storage(self):
        for impl in (REF,CAND):
            for body in (b"", b"x"*65537, b"\xff", b"abc\x1b", b"bare\rreturn"):
                self.call(impl, "draft", "--from", OWNER, "--to", DOT, body=body, code=1)
            body = "x"*65536
            self.prepare(self.draft(impl,body),impl,body)
            d = self.draft(impl)
            rid = d["id"]
            path = self.path(rid,"draft")
            original = path.read_bytes()
            path.unlink()
            os.mkfifo(path,0o600)
            self.call(impl,"show",rid,code=1)
            path.unlink()
            path.write_bytes(original);path.chmod(0o600)
            link = self.root / "hardlink"
            os.link(path,link)
            self.call(impl,"show",rid,code=1)
            link.unlink()
            alias = self.root/"alias"
            alias.symlink_to(self.box,target_is_directory=True)
            self.call(impl,"show",rid,outbox=alias,code=1)
            alias.unlink()
            path.chmod(0o644)
            self.call(impl,"show",rid,code=1)
            path.chmod(0o600)
        self.inventory()

    def test_concurrent_identical_binding_and_reply(self):
        p = self.prepare(self.draft()); rid = p["id"]
        raw = selected(p,sent=True)
        def both(impl, action, packet):
            return self.call(impl, action, rid, "--source-digest", digest(packet),
                             "--confirm", body=packet)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            values = [f.result(timeout=15) for f in
                      [pool.submit(both, impl,"bind-sent",raw) for impl in (REF,CAND)]]
            self.assertEqual(values[0],values[1])
            self.record(rid,"sent-binding",{"request_digest":p["request_digest"],
                        "message_id":ACTUAL,"source_digest":digest(raw),"body_digest":digest(BODY.encode())})
            answer = selected(values[0])
            values = [f.result(timeout=15) for f in
                      [pool.submit(both,impl,"import-reply",answer) for impl in (REF,CAND)]]
            self.assertEqual(values[0],values[1])
        self.record(rid,"reply",{"request_digest":p["request_digest"],"source_digest":digest(answer),
                    "body_digest":digest(REPLY.encode()),"message_id":REPLY_ID,"body":REPLY,
                    "request_message_id":ACTUAL})
        self.inventory()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    opts = ap.parse_args()
    REF, CAND = (p.resolve(strict=True) for p in (opts.reference,opts.candidate))
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(MailContract))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 8 and not result.skipped else 1)
