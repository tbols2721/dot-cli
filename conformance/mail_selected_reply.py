#!/usr/bin/env python3
"""Scoped native reply intake: synthetic selected messages, never real mail."""
import argparse
import concurrent.futures
import os
from pathlib import Path
import quopri
import random
import unittest

import mail_protocol as m


def alternative(p, *, reverse=False, html=b"<p>Different, ignored HTML.</p>"):
    fields = [
        ("From", m.DOT), ("To", m.OWNER), ("Subject", "Re: "+p["subject"]),
        ("Message-ID", m.REPLY_ID), ("In-Reply-To", p["message_id"]),
        ("MIME-Version", "1.0"), ("Content-Type", 'multipart/alternative; boundary="alt-1"'),
    ]
    plain = m.wire([("Content-Type", "text/plain; charset=utf-8"),
                    ("Content-Transfer-Encoding", "8bit")], m.REPLY.replace("\n","\r\n").encode())
    ignored = m.wire([("Content-Type", "text/html; charset=utf-8")], html)
    parts = (ignored, plain) if reverse else (plain, ignored)
    return m.wire(fields, b"--alt-1\r\n"+b"\r\n--alt-1\r\n".join(parts)+b"\r\n--alt-1--\r\n")


class SelectedReplyContract(unittest.TestCase):
    setUp = m.MailContract.setUp
    call = m.MailContract.call
    path = m.MailContract.path
    inventory = m.MailContract.inventory
    record = m.MailContract.record
    draft = m.MailContract.draft
    prepare = m.MailContract.prepare
    bind = m.MailContract.bind

    def prepared(self, binding=None):
        p = self.prepare(self.draft(m.REF), m.REF)
        if binding is None:
            return p
        return self.bind(p, m.selected(p, sent=True), m.REF, binding)

    def inspect_pair(self, p, raw, text):
        before = self.inventory()
        expected = self.call(m.REF,"inspect-reply",p["id"],body=raw)
        self.assertEqual(self.call(m.CAND,"inspect-reply",p["id"],body=raw), expected)
        self.assertEqual(expected["preview"],text)
        self.assertEqual(expected["request_message_id"],p["message_id"])
        self.assertEqual(expected["source_digest"],m.digest(raw))
        self.assertEqual(expected["body_digest"],m.digest(text.encode()))
        self.assertEqual(self.inventory(),before)
        return expected

    def exchange(self,p,raw,text=m.REPLY,writer=None):
        writer=m.CAND if writer is None else writer
        peer=m.REF if writer==m.CAND else m.CAND
        preview=self.inspect_pair(p,raw,text)
        args=("import-reply",p["id"],"--source-digest",preview["source_digest"],"--confirm")
        result=self.call(writer,*args,body=raw)
        self.assertEqual(result["state"],"reply_imported")
        self.assertEqual(result["reply"],text)
        fields={"body":text,"body_digest":m.digest(text.encode()), "source_digest":m.digest(raw),
                "request_digest":p["request_digest"],"message_id":preview["reply_message_id"]}
        if "generated_message_id" in p:
            fields["request_message_id"]=p["message_id"]
        self.record(p["id"],"reply",fields)
        before=self.inventory()
        self.assertEqual(self.call(peer,"show",p["id"]),result)
        self.assertEqual(self.call(peer,*args,body=raw),result)
        self.assertEqual(self.call(writer,*args,body=raw),result)
        self.assertEqual(self.inventory(),before)
        return result

    def test_two_way_provider_thread_and_legacy(self):
        for binder,writer in ((m.REF,m.CAND),(m.CAND,m.REF)):
            p=self.prepared(); bound=self.bind(p,m.selected(p,sent=True),m.REF,binder)
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-reply",p["id"],body=m.selected(p),code=1)
            raw=m.selected(bound,extra=(("References",m.ACTUAL),("Sender",m.DOT),("Reply-To",m.DOT)))
            self.exchange(bound,raw,writer=writer)
            # Binding a copy after an unbound reply must still fail.
            p=self.prepared()
            self.exchange(p,m.selected(p),writer=writer)
            self.call(m.CAND,"inspect-sent",p["id"],body=m.selected(p,sent=True),code=1)

    def test_supported_text_encodings_and_exact_body(self):
        for cte in ("7bit","8bit","base64","quoted-printable"):
            p=self.prepared(m.CAND)
            body="ASCII answer\nLast line." if cte=="7bit" else "Café, π, 😀.\nSecond line."
            raw=m.selected(p,text=body.replace("\n","\r\n"),cte=cte)
            if cte=="base64":
                # Encoded CRLF is body data, not wire separators.
                expect=body.replace("\n","\r\n")
            else:
                expect=body
            if cte=="quoted-printable":
                raw=m.selected(p,text="",cte=cte)+quopri.encodestring(body.replace("\n","\r\n").encode())
            self.exchange(p,raw,expect)
        p=self.prepared()
        body="  Exact space.\n\nTrailing line.\n"
        self.exchange(p,m.selected(p,text=body),body)
        p=self.prepared(m.REF)
        self.exchange(p,m.selected(p,text="z"*65536),"z"*65536)

    def test_bounded_multipart_plain_only(self):
        for reverse in (False,True):
            p=self.prepared(m.REF)
            raw=alternative(p,reverse=reverse,html=b"<img src='https://example.invalid/never-fetched'>\r\nOpaque")
            result=self.exchange(p,raw)
            self.assertNotIn("example.invalid/never-fetched",str(result))
            self.assertNotIn(b"<img",self.path(p["id"],"reply").read_bytes())
        p=self.prepared()
        quoted=alternative(p).replace(b"alt-1",b"alt:1")
        self.inspect_pair(p,quoted,m.REPLY)
        # Colon is permitted in a quoted boundary, not an unquoted RFC token.
        self.call(m.CAND,"inspect-reply",p["id"],body=quoted.replace(b'"alt:1"',b'alt:1'),code=1)
        self.call(m.REF,"inspect-reply",p["id"],body=quoted.replace(b'"alt:1"',b'alt:1'),code=1)
        self.call(m.CAND,"inspect-reply",p["id"],body=alternative(p,html=b"x\x1b"),code=1)
        raw=alternative(p); before=self.inventory()
        cases=[raw.replace(b"text/html",b"text/plain"),
               raw.replace(b"text/html",b"application/octet-stream"),
               raw.replace(b"text/html; charset=utf-8",b"text/html; charset=utf-8\r\nContent-Disposition: attachment"),
               raw.replace(b"--alt-1--",b"--alt-1"),
               raw+b"nonempty epilogue",raw.replace(b"\r\n\r\n--alt-1",b"\r\n\r\nnonempty preamble\r\n--alt-1",1),
               raw.replace(b"--alt-1--",b"--alt-1\r\nContent-Type: text/plain\r\n\r\nthird\r\n--alt-1--"),
               raw.replace(b"text/html",b"multipart/alternative"),
               raw.replace(b'text/html; charset=utf-8',b'text/html; charset=utf-8\r\nX-Unknown: opaque')]
        for bad in cases:
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-reply",p["id"],body=bad,code=1)
        self.assertEqual(self.inventory(),before)

    def test_shared_malformed_and_confirmation(self):
        p=self.prepared(m.CAND);rid=p["id"];raw=m.selected(p);before=self.inventory()
        cases=[]
        for fields in (
            {"From":m.OWNER},{"To":m.DOT},{"Subject":"Re: irrelevant"},
            {"In-Reply-To":None},{"In-Reply-To":"<other@example.invalid>"},
            {"Message-ID":p["message_id"]},{"Message-ID":p["generated_message_id"]},{"Message-ID":None},
            {"Cc":m.OWNER},{"Bcc":m.OWNER},{"Content-Disposition":"inline"},{"Content-ID":"<x>"},
            {"Content-Location":"https://example.invalid"},{"Content-Type":"text/html"},
            {"Content-Type":"text/plain; charset=latin1"},{"Content-Transfer-Encoding":"binary"},
            {"MIME-Version":"2.0"}):
            cases.append(m.selected(p,overrides=fields))
        for field in ("From","To","Subject","Message-ID","In-Reply-To","MIME-Version","Content-Type","Content-Transfer-Encoding"):
            cases.append(m.selected(p,extra=((field,"bad"),)))
        for field,addr in (("From",m.DOT),("To",m.OWNER)):
            for phrase in (".","Owner.","A.B","A....B"):
                cases.append(m.selected(p,overrides={field:phrase+" <"+addr+">"}))
        cases += [b"",b"x"*262145,raw.replace(b"\r\n",b"\n",1),
                  raw.replace(b"From:",b"\x1bFrom:",1),raw.replace(b"From:",b"From :",1),
                  m.selected(p,text=""),m.selected(p,text="x"*65537),
                  m.selected(p,text="x\x1b"),m.selected(p,text="x\rbare"),
                  raw.replace(b"Subject:",b"X-"+b"a"*1000+b":",1)]
        for bad in cases:
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-reply",rid,body=bad,code=1)
            self.assertEqual(self.inventory(),before)
        for impl in (m.REF,m.CAND):
            self.call(impl,"import-reply",rid,"--source-digest",m.digest(raw),body=raw,code=1)
            self.call(impl,"import-reply",rid,"--source-digest","0"*64,"--confirm",body=raw,code=1)
        self.assertEqual(self.inventory(),before)

    def test_strict_thread_and_opaque_routing(self):
        p=self.prepared(m.REF);rid=p["id"];before=self.inventory()
        stricter=[
            {"References":"<different@example.invalid>"},{"References":m.ACTUAL+" <different@example.invalid>"},
            {"Sender":m.OWNER},{"Reply-To":m.OWNER},{"Resent-To":m.OWNER},
            {"Message-ID":"<another@dot-cli.invalid>"},
            {"From":"Dot (comment) <"+m.DOT+">"},
            {"From":"=?UTF-8?Q?Dot?= <"+m.DOT+">"}]
        for fields in stricter:
            self.call(m.CAND,"inspect-reply",rid,body=m.selected(p,overrides=fields),code=1)
        for field in ("References","Sender","Reply-To"):
            value=m.ACTUAL if field=="References" else m.DOT
            self.call(m.CAND,"inspect-reply",rid,body=m.selected(p,extra=((field,value),(field,value))),code=1)
        for bad in ("\x9b","\u202e","\u2066"):
            self.call(m.CAND,"inspect-reply",rid,body=m.selected(p,text="x"+bad),code=1)
            self.call(m.CAND,"inspect-reply",rid,bad,code=1)
        self.assertEqual(self.inventory(),before)
        # These trace headers are opaque: neither authentication nor policy.
        raw=m.selected(p,extra=(("Authentication-Results","example.invalid; dkim=pass"),("Received","arbitrary trace")))
        self.exchange(p,raw)

    def test_replay_conflict_and_changed_raw(self):
        p=self.prepared(m.CAND);rid=p["id"];raw=m.selected(p);before=self.inventory()
        for i in range(8):
            changed=m.selected(p,extra=(("X-Trace",str(i)),))
            self.inspect_pair(p,changed,m.REPLY)
            for impl in (m.REF,m.CAND):
                self.call(impl,"import-reply",rid,"--source-digest",m.digest(raw),"--confirm",body=changed,code=1)
        self.assertEqual(self.inventory(),before)
        self.exchange(p,raw);before=self.inventory()
        for changed in (m.selected(p,text="another answer"),
                        m.selected(p,extra=(("X-Trace","different"),)),
                        m.selected(p,overrides={"Message-ID":"<different@example.invalid>"})):
            self.call(m.CAND,"inspect-reply",rid,body=changed,code=1)
            for impl in (m.REF,m.CAND):
                self.call(impl,"import-reply",rid,"--source-digest",m.digest(changed),"--confirm",body=changed,code=1)
        self.assertEqual(self.inventory(),before)

    def test_corrupt_state_and_private_files(self):
        d=self.draft(m.REF);rid=d["id"]
        self.call(m.CAND,"inspect-reply",rid,body=m.selected(d),code=1)
        self.call(m.REF,"deny",rid)
        self.call(m.CAND,"inspect-reply",rid,body=m.selected(d),code=1)
        p=self.prepared(m.CAND);rid=p["id"];raw=m.selected(p)
        for kind,field,value in (
            ("draft","bytes",1),("prepared","body","altered"),("prepared","request_digest","0"*64),
            ("sent-binding","request_digest","0"*64),("sent-binding","body_digest","0"*64)):
            path=self.path(rid,kind);original=path.read_bytes();obj=m.decode(original)
            obj[field]=value;path.write_bytes(m.encode(obj))
            self.call(m.CAND,"inspect-reply",rid,body=raw,code=1)
            self.call(m.CAND,"show",rid,code=1)
            self.assertFalse(self.path(rid,"reply").exists());path.write_bytes(original)
        path=self.path(rid,"prepared");original=path.read_bytes();path.unlink();os.mkfifo(path,0o600)
        self.call(m.CAND,"inspect-reply",rid,body=raw,code=1)
        path.unlink();path.write_bytes(original);path.chmod(0o600)
        alias=self.root/"alias";alias.symlink_to(self.box,target_is_directory=True)
        self.call(m.CAND,"inspect-reply",rid,body=raw,outbox=alias,code=1);alias.unlink()
        hard=self.root/"hard";os.link(path,hard)
        self.call(m.CAND,"inspect-reply",rid,body=raw,code=1);hard.unlink()
        self.exchange(p,raw)
        path=self.path(rid,"reply");original=path.read_bytes()
        for field,value in (("body","altered"),("source_digest","invalid"),
                            ("request_message_id","<old@example.invalid>"),("message_id",m.ACTUAL),
                            ("request_digest","0"*64),("body_digest","0"*64)):
            obj=m.decode(original);obj[field]=value;path.write_bytes(m.encode(obj))
            self.call(m.CAND,"show",rid,code=1)
            self.call(m.CAND,"import-reply",rid,"--source-digest",m.digest(raw),"--confirm",body=raw,code=1)
            path.write_bytes(original)
        path.write_bytes(original.replace(b'"schema":1',b'"schema":1,"schema":1'))
        self.call(m.CAND,"show",rid,code=1);path.write_bytes(original)

    def test_concurrent_reply_and_seeded_correlations(self):
        p=self.prepared(m.REF);rid=p["id"];before=self.inventory()
        rng=random.Random(8615)
        for i in range(40):
            key=rng.choice(("In-Reply-To","Subject","From","To"))
            current={"In-Reply-To":m.ACTUAL,"Subject":"Re: "+p["subject"],"From":m.DOT,"To":m.OWNER}[key]
            index=rng.randrange(len(current));other="!" if current[index]!="!" else "?"
            bad=m.selected(p,overrides={key:current[:index]+other+current[index+1:]})
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-reply",rid,body=bad,code=1)
            self.assertEqual(self.inventory(),before)
        raw=m.selected(p);args=("import-reply",rid,"--source-digest",m.digest(raw),"--confirm")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=[f.result(timeout=15) for f in [pool.submit(self.call,impl,*args,body=raw) for impl in (m.REF,m.CAND)]]
        self.assertEqual(results[0],results[1])
        self.exchange(p,raw)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    args=ap.parse_args()
    m.REF,m.CAND=(p.resolve(strict=True) for p in (args.reference,args.candidate))
    if m.REF==m.CAND:
        ap.error("Use distinct native candidate and Python reference.")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(SelectedReplyContract))
    raise SystemExit(not result.wasSuccessful())
