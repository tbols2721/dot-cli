#!/usr/bin/env python3
"""Scoped native local mail review/preparation/export/follow. Synthetic only."""
import argparse
import concurrent.futures
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import os
import pty
from pathlib import Path
import random
import subprocess
import time
import unittest

import mail_protocol as m


class PreparationContract(unittest.TestCase):
    setUp = m.MailContract.setUp
    call = m.MailContract.call
    path = m.MailContract.path
    inventory = m.MailContract.inventory
    record = m.MailContract.record
    draft = m.MailContract.draft
    prepare = m.MailContract.prepare
    bind = m.MailContract.bind
    reply = m.MailContract.reply

    def command(self, impl, *args, machine=True):
        return [str(impl), *(["--json"] if machine else []), "mail", "--outbox", str(self.box), *args]

    def environment(self):
        return {"PATH":"/usr/bin:/bin", "HOME":str(self.root), "XDG_STATE_HOME":str(self.root),
                "LC_ALL":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}

    def raw_refusal(self, impl, *args):
        result=subprocess.run(self.command(impl,*args,machine=False),stdin=subprocess.DEVNULL,
                              capture_output=True,cwd=self.root,env=self.environment(),timeout=10)
        self.assertEqual(result.returncode,1)
        self.assertEqual(result.stdout,b"")
        self.assertTrue(result.stderr.isascii())
        self.assertLessEqual(len(result.stderr),1024)
        self.assertTrue(all(32<=b<=126 for b in result.stderr.rstrip(b"\n")))
        self.assertNotIn(b"From:",result.stderr)
        self.assertNotIn(m.BODY.encode(),result.stderr)

    def test_native_creation_and_review_metadata_only(self):
        # Test actual native init on a second fresh explicit directory, then
        # read it from both clients. No dependency on Python's init.
        other = self.root/"native-outbox"
        for impl in (m.CAND,m.REF,m.CAND):
            self.assertEqual(self.call(impl,"init",outbox=other)["state"],"initialized")
        self.assertEqual(other.stat().st_mode & 0o777,0o700)
        self.assertEqual(list(other.iterdir()),[])
        start=datetime.now(timezone.utc)-timedelta(seconds=1)
        d=self.draft(m.CAND)
        end=datetime.now(timezone.utc)+timedelta(seconds=1)
        record=m.decode(self.path(d["id"],"draft").read_bytes())
        self.assertLessEqual(start,parsedate_to_datetime(record["date"]))
        self.assertLessEqual(parsedate_to_datetime(record["date"]),end)
        self.assertEqual(self.call(m.CAND,"show",d["id"]),self.call(m.REF,"show",d["id"]))
        self.assertNotIn("body",record)
        # Independent UUID/salt and no body leakage to durable draft records.
        d2=self.draft(m.CAND);r2=m.decode(self.path(d2["id"],"draft").read_bytes())
        self.assertNotEqual(d["id"],d2["id"])
        self.assertNotEqual(record["salt"],r2["salt"])
        self.assertNotEqual(record["digest"],r2["digest"])

    def test_exact_mixed_client_preparation_and_wire(self):
        for creator,writer in ((m.REF,m.CAND),(m.CAND,m.REF),(m.CAND,m.CAND)):
            for text in (m.BODY,"a\r\nb\nc\n","  Leading and trailing.  ","z"*65536):
                p=self.prepare(self.draft(creator,text),writer,text)
                rid=p["id"];before=self.inventory()
                self.assertEqual(self.call(m.REF,"compose",rid),self.call(m.CAND,"compose",rid))
                self.assertEqual(self.call(m.CAND,"compose",rid)["body"],text)
                self.assertEqual(self.call(m.REF,"export",rid,"--confirm",raw=True),self.call(m.CAND,"export",rid,"--confirm",raw=True))
                self.assertEqual(self.call(m.CAND,"prepare",rid,"--request-digest",p["request_digest"],"--confirm",body=text.encode()),p)
                self.assertEqual(self.inventory(),before)

    def test_bounded_input_and_address_differential(self):
        before=self.inventory()
        valid=["a@example.invalid","a.b+tag@example.invalid","a_b-2@EXAMPLE.INVALID"]
        for addr in valid:
            for impl in (m.REF,m.CAND):
                d=self.call(impl,"draft","--to",m.DOT,"--from",addr,body=b"Exact request.")
                self.assertEqual(d["from"],addr.split("@")[0]+"@example.invalid")
        baseline=self.inventory()
        self.assertEqual(len(baseline),len(before)+6)
        addresses=["","a@invalid","a..b@example.invalid","a@example..invalid",
                   "a@-example.invalid","a@example-.invalid","a@exam_ple.invalid",
                   "a@example.invalid,b@example.invalid","Name <a@example.invalid>",
                   "a@example.invalid\nBcc: x@example.invalid","a@example.invalid\x1b",
                   "a@exämple.invalid","a@"+"x"*64+".invalid","a"*65+"@example.invalid"]
        for addr in addresses:
            for impl in (m.REF,m.CAND):
                self.call(impl,"draft","--from",addr,"--to",m.DOT,body=b"synthetic",code=1)
                self.call(impl,"draft","--from",m.OWNER,"--to",addr,body=b"synthetic",code=1)
        for bad in (b"",b"x"*65537,b"\xff",b"x\x1b",b"x\rbare",b"x\x00"):
            for impl in (m.REF,m.CAND):
                self.call(impl,"draft","--from",m.OWNER,"--to",m.DOT,body=bad,code=1)
        for bad in ("x\u202e","x\u009b","x\u2066"):
            self.call(m.CAND,"draft","--from",m.OWNER,"--to",m.DOT,body=bad.encode(),code=1)
        self.call(m.CAND,"draft","--from",m.OWNER,"--from",m.OWNER,"--to",m.DOT,body=b"x",code=1)
        self.call(m.CAND,"draft","--from",m.OWNER,"--to","sender@EXAMPLE.INVALID",body=b"x",code=1)
        self.assertEqual(self.inventory(),baseline)

    def test_confirm_and_mutated_review_metadata(self):
        d=self.draft(m.CAND);rid=d["id"];baseline=self.inventory()
        args=("prepare",rid,"--request-digest",d["request_digest"])
        rng=random.Random(2029)
        for i in range(40):
            n=rng.randrange(len(m.BODY));c="!" if m.BODY[n]!="!" else "?"
            text=m.BODY[:n]+c+m.BODY[n+1:]
            for impl in (m.REF,m.CAND):
                self.call(impl,*args,"--confirm",body=text.encode(),code=1)
            self.assertEqual(self.inventory(),baseline)
        for impl in (m.REF,m.CAND):
            self.call(impl,*args,body=m.BODY.encode(),code=1)
            self.call(impl,"prepare",rid,"--request-digest","0"*64,"--confirm",body=m.BODY.encode(),code=1)
        self.assertEqual(self.inventory(),baseline)
        path=self.path(rid,"draft");original=path.read_bytes()
        for k,v in (("bytes",1),("from","different@example.invalid"),("to","different@example.invalid"),
                    ("date","Thu, 01 Jan 1970 00:00:00 +0000"),("salt","0"*32),("digest","0"*64),("schema",True)):
            data=m.decode(original);data[k]=v;path.write_bytes(m.encode(data))
            current=self.inventory()
            self.call(m.CAND,*args,"--confirm",body=m.BODY.encode(),code=1)
            self.assertEqual(self.inventory(),current)
            self.assertFalse(self.path(rid,"prepared").exists())
            path.write_bytes(original)
        path.write_bytes(original.replace(b'"schema":1',b'"schema":1,"schema":1'))
        self.call(m.CAND,*args,"--confirm",body=m.BODY.encode(),code=1)
        path.write_bytes(original)
        self.prepare(d,m.CAND)

    def test_denial_and_concurrent_prepare(self):
        d=self.draft(m.CAND);rid=d["id"]
        denied=self.call(m.CAND,"deny",rid);before=self.inventory()
        self.assertEqual(denied["state"],"denied")
        self.assertEqual(self.call(m.REF,"deny",rid),denied)
        self.assertEqual(self.call(m.CAND,"deny",rid),denied)
        self.call(m.CAND,"prepare",rid,"--request-digest",d["request_digest"],"--confirm",body=m.BODY.encode(),code=1)
        self.assertEqual(self.inventory(),before)
        d=self.draft(m.CAND);rid=d["id"]
        args=("prepare",rid,"--request-digest",d["request_digest"],"--confirm")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=[f.result(timeout=15) for f in [pool.submit(self.call,impl,*args,body=m.BODY.encode()) for impl in (m.CAND,m.REF)]]
        self.assertEqual(results[0],results[1])
        before=self.inventory()
        self.prepare(d,m.CAND)
        for impl in (m.CAND,m.REF):
            self.call(impl,"deny",rid,code=1)
        self.assertEqual(self.inventory(),before)

    def test_export_requires_consent_nonterminal_and_current_state(self):
        p=self.prepare(self.draft(m.CAND),m.CAND);rid=p["id"];before=self.inventory()
        for impl in (m.REF,m.CAND):
            self.call(impl,"export",rid,"--confirm",code=1) # --json
            self.raw_refusal(impl,"export",rid)
            master,slave=pty.openpty()
            try:
                result=subprocess.run(self.command(impl,"export",rid,"--confirm",machine=False),stdin=subprocess.DEVNULL,stdout=slave,stderr=subprocess.PIPE,cwd=self.root,env=self.environment(),timeout=10)
                self.assertEqual(result.returncode,1)
                self.assertNotIn(b"From:",result.stderr)
                self.assertNotIn(m.BODY.encode(),result.stderr)
                os.set_blocking(master,False)
                with self.assertRaises(BlockingIOError): os.read(master,4096)
            finally:
                os.close(slave);os.close(master)
        self.assertEqual(self.inventory(),before)
        bound=self.bind(p,m.selected(p,sent=True),m.CAND,m.REF);before=self.inventory()
        self.call(m.CAND,"compose",rid,code=1)
        self.raw_refusal(m.CAND,"export",rid,"--confirm")
        self.assertEqual(self.inventory(),before)
        p=self.prepare(self.draft(m.CAND),m.CAND)
        self.reply(p,m.selected(p),m.CAND,m.CAND)
        self.call(m.CAND,"compose",p["id"],code=1)
        # Deliberately stricter than Python: no export after *any* imported reply.
        self.raw_refusal(m.CAND,"export",p["id"],"--confirm")

    def test_local_follow_pending_and_explicit_import(self):
        d=self.draft(m.CAND);rid=d["id"];before=self.inventory()
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0")["state"],"draft")
        self.assertEqual(self.inventory(),before)
        p=self.prepare(d,m.CAND);before=self.inventory()
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0",code=2),p)
        for invalid in ("-1","61","+-0","nan","9999999999999999999999"):
            self.call(m.CAND,"follow",rid,"--seconds",invalid,code=1)
        self.assertEqual(self.inventory(),before)
        # A real finite wait on pending local state, not only a zero timeout.
        start=time.monotonic()
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","1",code=2),p)
        self.assertGreaterEqual(time.monotonic()-start,.9)
        self.assertEqual(self.inventory(),before)
        bound=self.bind(p,m.selected(p,sent=True),m.CAND,m.CAND)
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0",code=2),bound)
        start=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            f=pool.submit(self.call,m.CAND,"follow",rid,"--seconds","5")
            time.sleep(.30)
            self.assertFalse(f.done())
            final=self.reply(bound,m.selected(bound),m.REF,m.REF)
            result=f.result(timeout=7)
        self.assertEqual(result,final)
        self.assertLess(time.monotonic()-start,5)
        # Full native-only local lifecycle; Python reads back exact final data.
        p=self.prepare(self.draft(m.CAND),m.CAND)
        bound=self.bind(p,m.selected(p,sent=True),m.CAND,m.CAND)
        final=self.reply(bound,m.selected(bound),m.CAND,m.CAND)
        self.assertEqual(self.call(m.CAND,"follow",p["id"],"--seconds","0"),final)
        self.assertEqual(self.call(m.REF,"show",p["id"]),final)
        before=self.inventory()
        self.assertEqual(self.call(m.CAND,"prepare",p["id"],"--request-digest",p["request_digest"],"--confirm",body=m.BODY.encode()),final)
        self.assertEqual(self.inventory(),before)

    def test_unsafe_outbox_and_corrupt_prepared_refused(self):
        p=self.prepare(self.draft(m.CAND),m.CAND);rid=p["id"]
        alias=self.root/"alias";alias.symlink_to(self.box,target_is_directory=True)
        self.call(m.CAND,"init",outbox=alias,code=1)
        self.call(m.CAND,"draft","--from",m.OWNER,"--to",m.DOT,body=b"x",outbox=alias,code=1);alias.unlink()
        path=self.path(rid,"prepared");original=path.read_bytes()
        path.unlink();os.mkfifo(path,0o600)
        self.raw_refusal(m.CAND,"export",rid,"--confirm")
        path.unlink();path.write_bytes(original);path.chmod(0o600)
        hard=self.root/"hard";os.link(path,hard)
        self.call(m.CAND,"compose",rid,code=1);hard.unlink()
        path.chmod(0o644);self.call(m.CAND,"compose",rid,code=1);path.chmod(0o600)
        for k,v in (("body","other"),("message_digest","0"*64),("request_digest","0"*64)):
            data=m.decode(original);data[k]=v;path.write_bytes(m.encode(data))
            self.raw_refusal(m.CAND,"export",rid,"--confirm")
            self.call(m.CAND,"compose",rid,code=1)
            path.write_bytes(original)
        self.inventory()


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    args=ap.parse_args()
    m.REF,m.CAND=(p.resolve(strict=True) for p in (args.reference,args.candidate))
    if m.REF==m.CAND:
        ap.error("Use distinct native candidate and Python reference.")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PreparationContract))
    raise SystemExit(not result.wasSuccessful())
