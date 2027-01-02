#!/usr/bin/env python3
"""Scoped native selected-Sent conformance: Python prepares; legacy fixtures may import replies.
Not the full mail_protocol.py gate. Synthetic, explicitly selected files only.
"""
import argparse
import concurrent.futures
import os
from pathlib import Path
import quopri
import unittest

import mail_protocol as m


class SentBindingContract(unittest.TestCase):
    # Reuse independent fixture/byte oracle and process sandbox convention,
    # not the reference implementation's parser or state code.
    setUp = m.MailContract.setUp
    call = m.MailContract.call
    path = m.MailContract.path
    inventory = m.MailContract.inventory
    record = m.MailContract.record
    draft = m.MailContract.draft
    prepare = m.MailContract.prepare

    def prepared(self, body=m.BODY):
        return self.prepare(self.draft(m.REF, body), m.REF, body)

    def inspect_pair(self, p, raw):
        before = self.inventory()
        result = self.call(m.REF, "inspect-sent", p["id"], body=raw)
        self.assertEqual(self.call(m.CAND, "inspect-sent", p["id"], body=raw), result)
        self.assertEqual(self.inventory(), before)
        return result

    def bind_pair(self, p, raw, writer=None):
        writer = m.CAND if writer is None else writer
        preview = self.inspect_pair(p, raw)
        reader = m.REF if writer == m.CAND else m.CAND
        args = ("bind-sent", p["id"], "--source-digest", preview["source_digest"], "--confirm")
        bound = self.call(writer, *args, body=raw)
        before = self.inventory()
        self.assertEqual(self.call(reader, *args, body=raw), bound)
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.call(m.CAND, "show", p["id"]), self.call(m.REF, "show", p["id"]))
        self.record(p["id"], "sent-binding", {
            "request_digest": p["request_digest"], "message_id": preview["message_id"],
            "source_digest": preview["source_digest"], "body_digest": preview["body_digest"]})
        return bound

    def test_capability_and_unsupported_actions(self):
        cap = self.call(m.CAND, "capabilities")
        self.assertIs(cap["selected_sent_binding"], True)
        self.assertIs(cap["selected_reply_import"], True)
        self.assertIs(cap["prepare_rfc5322"], True)
        for k in ("mail_client_invocation",
                  "email_transport", "mailbox_access", "automatic_send", "direct_dot_api"):
            self.assertIs(cap[k], False)
        before = self.inventory()
        for action in ("send", "mailbox", "login"):
            self.call(m.CAND, action, "00000000-0000-4000-8000-000000000000", code=1)
        self.assertEqual(self.inventory(), before)

    def test_bidirectional_sent_record_and_python_reply(self):
        for writer in (m.REF, m.CAND):
            p = self.prepared()
            raw = m.selected(p, sent=True, text=m.BODY+"\n")
            bound = self.bind_pair(p, raw, writer)
            self.assertEqual(bound["state"], "selected_sent_bound")
            self.assertEqual(bound["message_id"], m.ACTUAL)
            self.assertEqual(bound["generated_message_id"], p["message_id"])
            # The reference must refuse obsolete thread after Rust binding.
            self.call(m.REF, "inspect-reply", p["id"], body=m.selected(p), code=1)
            reply = m.selected(bound)
            pr = self.call(m.REF, "inspect-reply", p["id"], body=reply)
            final = self.call(m.REF, "import-reply", p["id"], "--source-digest",
                              pr["source_digest"], "--confirm", body=reply)
            self.assertEqual(final["reply"], m.REPLY)
            self.assertEqual(self.call(m.CAND, "show", p["id"]), final)
            before = self.inventory()
            self.assertEqual(self.call(m.CAND, "bind-sent", p["id"], "--source-digest",
                                      m.digest(raw), "--confirm", body=raw), final)
            self.assertEqual(self.inventory(), before)

    def test_supported_wire_variants_and_exact_body(self):
        for cte in ("7bit", "8bit", "base64", "quoted-printable"):
            body = "ASCII request\nNext line." if cte=="7bit" else m.BODY
            p=self.prepared(body)
            if cte=="quoted-printable":
                raw = m.selected(p, sent=True, text="", cte=cte)
                raw += quopri.encodestring(body.replace("\n","\r\n").encode())
            else:
                raw=m.selected(p,sent=True,text=body.replace("\n","\r\n"),cte=cte)
            raw=raw.replace(b"From: "+m.OWNER.encode(), b"From: Owner_Test-Name <"+m.OWNER.encode()+b">")
            raw=raw.replace(b"Subject: Dot CLI request ",b"Subject: Dot CLI\r\n request ")
            # Exact same mailbox after domain-only case normalization.
            raw=raw.replace(b"To: "+m.DOT.encode(), b"To: recipient@EXAMPLE.INVALID")
            self.bind_pair(p, raw)
        # Existing prepared CRLF is not silently changed in durable digest.
        body = "First\r\nSecond"
        p=self.prepared(body)
        self.bind_pair(p, m.selected(p, sent=True,text="First\nSecond",cte="base64"))
        # Explicit same generated ID is allowed, not guessed different local ID.
        p=self.prepared()
        self.bind_pair(p,m.selected(p,sent=True,overrides={"Message-ID":p["message_id"]}))

    def test_shared_refusal_and_no_overwrite(self):
        p=self.prepared();rid=p["id"];raw=m.selected(p,sent=True)
        cases=[m.selected(p,sent=True,text=m.BODY+x) for x in (" altered","\n\n","\x1b","\rbare")]
        for headers in (
            {"From":m.DOT},{"To":m.OWNER},{"Subject":"Wrong"},{"Cc":m.DOT},{"Bcc":m.DOT},
            {"Message-ID":None},{"Message-ID":"<other@dot-cli.invalid>"},
            {"Sender":m.DOT},{"Reply-To":m.DOT},{"In-Reply-To":m.ACTUAL},{"References":m.ACTUAL},
            {"Resent-To":m.DOT},{"Content-Type":"multipart/alternative; boundary=x"},
            {"Content-Disposition":"attachment"},{"Content-ID":"<x>"},{"Content-Location":"https://example.invalid"},
            {"Content-Type":"text/html"},{"Content-Transfer-Encoding":"binary"},{"MIME-Version":"2.0"},
            {"Content-Type":"text/plain; charset=iso-8859-1"}):
            cases.append(m.selected(p,sent=True,overrides=headers))
        # Unquoted period display phrases trigger reference parser defects.
        # Check every controlled address, including redundant Sender/Reply-To.
        for field,mailbox in (("From",m.OWNER),("To",m.DOT),("Sender",m.OWNER),("Reply-To",m.OWNER)):
            for name in (".","Owner.","A. B","A.B","A....B","..."):
                cases.append(m.selected(p,sent=True,overrides={field:name+" <"+mailbox+">"}))
        for field in ("From","To","Subject","Message-ID","Content-Type","MIME-Version","Content-Transfer-Encoding"):
            cases.append(m.selected(p,sent=True,extra=((field,"bad"),)))
        cases += [b"",b"x"*262145,b"From: "+b"x"*17000+b"\n\nbody",
                  raw.replace(b"From:",b"\x1bFrom:",1),raw.replace(b"\r\n",b"\n",1),
                  raw.replace(b"From:",b" From:",1),raw.replace(b"Message-ID:",b"Message-ID :",1),
                  raw.replace(b"From:",b"From: x\r\nFrom:",1)]
        before=self.inventory()
        for bad in cases:
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-sent",rid,body=bad,code=1)
                self.assertEqual(self.inventory(),before)
        for impl in (m.REF,m.CAND):
            self.call(impl,"bind-sent",rid,"--source-digest",m.digest(raw),body=raw,code=1)
            self.call(impl,"bind-sent",rid,"--source-digest","0"*64,"--confirm",body=raw,code=1)
            self.assertEqual(self.inventory(),before)
        self.bind_pair(p,raw)
        before=self.inventory()
        changed=m.selected(p,sent=True,overrides={"Message-ID":"<other@example.invalid>"})
        for impl in (m.REF,m.CAND):
            self.call(impl,"bind-sent",rid,"--source-digest",m.digest(changed),"--confirm",body=changed,code=1)
        self.assertEqual(self.inventory(),before)

    def test_strict_subset_and_safe_terminal(self):
        p=self.prepared();rid=p["id"]
        stricter=[
            m.selected(p,sent=True,overrides={"From":"Owner (comment) <"+m.OWNER+">"}),
            m.selected(p,sent=True,overrides={"From":"=?UTF-8?Q?Owner?= <"+m.OWNER+">"}),
            m.selected(p,sent=True,text=m.BODY+"\u202e"),
            m.selected(p,sent=True,overrides={"To":"A: "+m.DOT+";"}),
            m.selected(p,sent=True,overrides={"Content-Type":"text/plain; charset=utf-8; charset=utf-8"}),
        ]
        before=self.inventory()
        for raw in stricter:
            self.call(m.CAND,"inspect-sent",rid,body=raw,code=1)
        for bad in ("\x1b[31m","\x9b","\u202e"):
            self.call(m.CAND,"inspect-sent",rid,bad,code=1)
            self.call(m.CAND,bad,rid,code=1)
        self.assertEqual(self.inventory(),before)

    def test_existing_state_and_tampered_records(self):
        d=self.draft(m.REF);rid=d["id"]
        raw=m.selected(d,sent=True)
        self.assertEqual(self.call(m.CAND,"show",rid)["state"],"draft")
        self.call(m.CAND,"inspect-sent",rid,body=raw,code=1)
        self.call(m.REF,"deny",rid)
        self.assertEqual(self.call(m.CAND,"show",rid)["state"],"denied")
        self.call(m.CAND,"inspect-sent",rid,body=raw,code=1)
        p=self.prepared();rid=p["id"];raw=m.selected(p,sent=True)
        for kind,field,value in (
                ("draft","bytes",1),("draft","date","Tue, 01 Jan 2027 00:00:00 +0000"),
                ("draft","from","altered@example.invalid"),("draft","schema",True),
                ("prepared","body","altered"),("prepared","message_digest","0"*64),
                ("prepared","request_digest","0"*64)):
            path=self.path(rid,kind);orig=path.read_bytes()
            data=m.decode(orig);data[field]=value;path.write_bytes(m.encode(data))
            self.call(m.CAND,"inspect-sent",rid,body=raw,code=1)
            self.call(m.CAND,"show",rid,code=1)
            self.assertFalse(self.path(rid,"sent-binding").exists())
            path.write_bytes(orig)
        path=self.path(rid,"draft");orig=path.read_bytes()
        path.write_bytes(orig.replace(b'"schema":1',b'"schema":1,"schema":1'))
        self.call(m.CAND,"show",rid,code=1)
        path.write_bytes(orig)
        self.bind_pair(p,raw)
        path=self.path(rid,"sent-binding");orig=path.read_bytes()
        for field,value in (("message_id","<other@dot-cli.invalid>"),("source_digest","x"*64),("body_digest","0"*64),("request_digest","0"*64)):
            x=m.decode(orig);x[field]=value;path.write_bytes(m.encode(x))
            self.call(m.CAND,"show",rid,code=1)
            self.call(m.CAND,"bind-sent",rid,"--source-digest",m.digest(raw),"--confirm",body=raw,code=1)
            path.write_bytes(orig)
        # Legacy unbound reply never permits later binding.
        p=self.prepared();rid=p["id"];reply=m.selected(p)
        self.call(m.REF,"import-reply",rid,"--source-digest",m.digest(reply),"--confirm",body=reply)
        before=self.inventory()
        self.call(m.CAND,"inspect-sent",rid,body=m.selected(p,sent=True),code=1)
        self.assertEqual(self.inventory(),before)

    def test_finite_body_mutation_contract(self):
        import random
        rng=random.Random(6417)
        p=self.prepared();rid=p["id"];before=self.inventory()
        # No probabilistic pass criterion: 40 deterministic exact-body mismatches.
        for i in range(40):
            n=rng.randrange(len(m.BODY))
            replacement=chr(65+(i%26))
            if replacement==m.BODY[n]:
                replacement="!"
            altered=m.BODY[:n]+replacement+m.BODY[n+1:]
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-sent",rid,body=m.selected(p,sent=True,text=altered),code=1)
            self.assertEqual(self.inventory(),before)
        # Deliberately wrong source digest with 8 distinct otherwise valid raw
        # messages (routing header changes raw bytes but may preserve meaning).
        raw=m.selected(p,sent=True)
        for i in range(8):
            changed=m.selected(p,sent=True,extra=(("X-Synthetic-Trace",str(i)),))
            self.inspect_pair(p,changed)
            self.call(m.CAND,"bind-sent",rid,"--source-digest",m.digest(raw),"--confirm",body=changed,code=1)
            self.assertEqual(self.inventory(),before)

    def test_private_files_concurrency_and_bounds(self):
        p=self.prepared();rid=p["id"];raw=m.selected(p,sent=True)
        path=self.path(rid,"prepared");orig=path.read_bytes()
        path.unlink();os.mkfifo(path,0o600)
        self.call(m.CAND,"show",rid,code=1)
        path.unlink();path.write_bytes(orig);path.chmod(0o600)
        alias=self.root/"alias";alias.symlink_to(self.box,target_is_directory=True)
        self.call(m.CAND,"show",rid,outbox=alias,code=1);alias.unlink()
        hard=self.root/"hard";os.link(path,hard)
        self.call(m.CAND,"show",rid,code=1);hard.unlink()
        path.chmod(0o644);self.call(m.CAND,"show",rid,code=1);path.chmod(0o600)
        args=("bind-sent",rid,"--source-digest",m.digest(raw),"--confirm")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            values=[f.result(timeout=15) for f in [pool.submit(self.call,impl,*args,body=raw)
                                                    for impl in (m.REF,m.CAND)]]
        self.assertEqual(values[0],values[1]);self.inventory()
        # Max reviewed body and independent provider encoding.
        body="x"*65536;p=self.prepared(body)
        self.bind_pair(p,m.selected(p,sent=True,text=body,cte="base64"))
        p=self.prepared()
        self.call(m.CAND,"inspect-sent",p["id"],body=b"x"*262145,code=1)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    args=ap.parse_args()
    m.REF,m.CAND=(p.resolve(strict=True) for p in (args.reference,args.candidate))
    if m.REF==m.CAND:
        ap.error("Use distinct native candidate and Python reference.")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(SentBindingContract))
    raise SystemExit(not result.wasSuccessful())
