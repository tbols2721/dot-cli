#!/usr/bin/env python3
"""Scoped C preparation/readback; selected-file fixture intake uses full reference here."""
import argparse
import concurrent.futures
import fcntl
import os
from pathlib import Path
import pty
import resource
import signal
import subprocess
import time
import unittest

import mail_protocol as m
from mail_prepare import PreparationContract as Shared


class CPreparationContract(unittest.TestCase):
    # Reuse the unchanged Python/Rust independent prep fixture's six
    # preparation-only groups, never substitute reference for a candidate
    # command that is claimed implemented. Add bounded readback-only cases.
    setUp = Shared.setUp
    call = Shared.call
    path = Shared.path
    inventory = Shared.inventory
    record = Shared.record
    draft = Shared.draft
    prepare = Shared.prepare
    bind = Shared.bind
    reply = Shared.reply
    command = Shared.command
    environment = Shared.environment
    raw_refusal = Shared.raw_refusal
    test_native_creation_and_review_metadata_only = Shared.test_native_creation_and_review_metadata_only
    test_exact_mixed_client_preparation_and_wire = Shared.test_exact_mixed_client_preparation_and_wire
    test_bounded_input_and_address_differential = Shared.test_bounded_input_and_address_differential
    test_confirm_and_mutated_review_metadata = Shared.test_confirm_and_mutated_review_metadata
    test_denial_and_concurrent_prepare = Shared.test_denial_and_concurrent_prepare
    test_unsafe_outbox_and_corrupt_prepared_refused = Shared.test_unsafe_outbox_and_corrupt_prepared_refused

    def test_scoped_capabilities_and_rejected_cli(self):
        help_result=subprocess.run([str(m.CAND),"mail","--help"],capture_output=True,cwd=self.root,
                                   env=self.environment(),timeout=10)
        self.assertEqual(help_result.returncode,0);self.assertEqual(help_result.stderr,b"")
        self.assertIn(b"Selected reply: inspect-reply ID | import-reply ID",help_result.stdout)
        caps=self.call(m.CAND,"capabilities")
        self.assertIs(caps["prepare_rfc5322"],True)
        self.assertIs(caps["selected_sent_binding"],True)
        self.assertIs(caps["selected_reply_import"],True)
        for key in ("mail_client_invocation",
                    "mailbox_access","email_transport","automatic_send","direct_dot_api"):
            self.assertIs(caps[key],False)
        p=self.prepare(self.draft(m.CAND),m.CAND);rid=p["id"];before=self.inventory()
        for action in ("send","login"):
            self.call(m.CAND,action,rid,body=m.selected(p),code=1)
        self.call(m.CAND,"import-reply",rid,body=m.selected(p),code=1)
        for args in (("bind-sent",rid,"--source-digest",m.digest(m.selected(p,sent=True))),
                     ("prepare",rid,"--request-digest",p["request_digest"],"--confirm","--confirm"),
                     ("prepare",rid,"--request-digest",p["request_digest"],"--request-digest",p["request_digest"],"--confirm"),
                     ("compose",rid,"--confirm"),("follow",rid,"--seconds","0","--seconds","1"),
                     ("draft","--from",m.OWNER,"--to",m.DOT,"--to",m.DOT)):
            self.call(m.CAND,*args,body=m.BODY.encode(),code=1)
        for bad in ("\x1b[31m","\x9b","\u202e"):
            self.call(m.CAND,"show",rid,bad,code=1)
            self.call(m.CAND,bad,rid,code=1)
        self.assertEqual(self.inventory(),before)

    def test_export_consent_terminal_sink_and_closed_states(self):
        p=self.prepare(self.draft(m.CAND),m.CAND);rid=p["id"];before=self.inventory()
        self.call(m.CAND,"export",rid,"--confirm",code=1)
        self.raw_refusal(m.CAND,"export",rid)
        master,slave=pty.openpty()
        try:
            result=subprocess.run(self.command(m.CAND,"export",rid,"--confirm",machine=False),
                stdin=subprocess.DEVNULL,stdout=slave,stderr=subprocess.PIPE,cwd=self.root,env=self.environment(),timeout=10)
            self.assertEqual(result.returncode,1);self.assertNotIn(b"From:",result.stderr)
            os.set_blocking(master,False)
            with self.assertRaises(BlockingIOError):os.read(master,4096)
        finally:
            os.close(slave);os.close(master)
        self.assertEqual(self.inventory(),before)
        # Independently validate exact reference-generated selected records
        # and refuse re-export.
        bound=self.bind(p,m.selected(p,sent=True),m.REF,m.REF)
        before=self.inventory()
        self.assertEqual(self.call(m.CAND,"show",rid),bound)
        self.call(m.CAND,"compose",rid,code=1)
        self.raw_refusal(m.CAND,"export",rid,"--confirm")
        self.assertEqual(self.inventory(),before)
        p=self.prepare(self.draft(m.CAND),m.CAND)
        result=self.reply(p,m.selected(p),m.REF,m.REF)
        self.assertEqual(self.call(m.CAND,"show",p["id"]),result)
        self.call(m.CAND,"compose",p["id"],code=1)
        self.raw_refusal(m.CAND,"export",p["id"],"--confirm")
        # Output sink is not atomic: at least 256 bytes read then peer close.
        p=self.prepare(self.draft(m.CAND,"x"*65536),m.CAND,"x"*65536)
        before=self.inventory()
        with subprocess.Popen(self.command(m.CAND,"export",p["id"],"--confirm",machine=False),
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=self.root,
            env=self.environment()) as proc:
            self.assertEqual(len(proc.stdout.read(256)),256)
            proc.stdout.close()
            self.assertEqual(proc.wait(timeout=10),1)
            self.assertIn(b"partial bytes",proc.stderr.read())
        self.assertEqual(self.inventory(),before)

    def test_local_follow_and_strict_bound_reply_readback(self):
        d=self.draft(m.CAND);rid=d["id"];before=self.inventory()
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0")["state"],"draft")
        self.assertEqual(self.inventory(),before)
        p=self.prepare(d,m.CAND);before=self.inventory()
        for timeout in ("-1","61","+-0","nan","99999999999999999999"):
            self.call(m.CAND,"follow",rid,"--seconds",timeout,code=1)
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0",code=2),p)
        start=time.monotonic()
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","1",code=2),p)
        self.assertGreaterEqual(time.monotonic()-start,.9);self.assertEqual(self.inventory(),before)
        bound=self.bind(p,m.selected(p,sent=True),m.REF,m.REF)
        self.assertEqual(self.call(m.CAND,"follow",rid,"--seconds","0",code=2),bound)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            f=pool.submit(self.call,m.CAND,"follow",rid,"--seconds","5")
            time.sleep(.30);self.assertFalse(f.done())
            result=self.reply(bound,m.selected(bound),m.REF,m.REF)
            self.assertEqual(f.result(timeout=7),result)
        self.assertEqual(self.call(m.CAND,"show",rid),result)
        before=self.inventory()
        self.assertEqual(self.call(m.CAND,"prepare",rid,"--request-digest",p["request_digest"],"--confirm",body=m.BODY.encode()),result)
        self.assertEqual(self.inventory(),before)
        for kind,changes in (
            ("sent-binding",(("message_id","<another@dot-cli.invalid>"),("source_digest","x"*64),
                             ("body_digest","0"*64),("request_digest","0"*64))),
            ("reply",(("request_message_id",p["message_id"]),("source_digest","x"*64),
                      ("body_digest","0"*64),("message_id",m.ACTUAL),("body","altered"),
                      ("request_digest","0"*64)))):
            path=self.path(rid,kind);original=path.read_bytes()
            for key,value in changes:
                obj=m.decode(original);obj[key]=value;path.write_bytes(m.encode(obj))
                bad=self.inventory()
                self.call(m.CAND,"show",rid,code=1)
                self.call(m.CAND,"follow",rid,"--seconds","0",code=1)
                self.raw_refusal(m.CAND,"export",rid,"--confirm")
                self.assertEqual(self.inventory(),bad);path.write_bytes(original)
            path.write_bytes(original.replace(b'"schema":1',b'"schema":1,"schema":1'))
            self.call(m.CAND,"show",rid,code=1);path.write_bytes(original)
        self.assertEqual(self.call(m.CAND,"show",rid),result)

    def test_held_lock_and_atomic_partial_publication(self):
        d=self.draft(m.CAND);rid=d["id"];before=self.inventory()
        args=("prepare",rid,"--request-digest",d["request_digest"],"--confirm")
        lock=os.open(self.box,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            start=time.monotonic()
            self.call(m.CAND,*args,body=m.BODY.encode(),code=1)
            self.assertGreaterEqual(time.monotonic()-start,1.8)
            self.assertLess(time.monotonic()-start,7)
            self.assertEqual(self.inventory(),before)
        finally:os.close(lock)
        def limit():
            resource.setrlimit(resource.RLIMIT_FSIZE,(32,32))
            signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
        r=subprocess.run(self.command(m.CAND,*args),input=m.BODY.encode(),capture_output=True,
            cwd=self.root,env=self.environment(),timeout=10,preexec_fn=limit)
        self.assertEqual(r.returncode,1);self.assertEqual(r.stdout,b"")
        self.assertEqual(self.inventory(),before) # no pending or incomplete record
        p=self.prepare(d,m.CAND)
        self.assertEqual(self.call(m.REF,"show",rid),p)

    def test_maximum_wire_and_calendar_validation(self):
        # Worst permitted line-ending expansion; and exact multi-byte cap.
        for body in ("\n"*65536,"😀"*16384):
            self.prepare(self.draft(m.CAND,body),m.CAND,body)
        d=self.draft(m.CAND);path=self.path(d["id"],"draft");original=path.read_bytes()
        for date in ("Fri, 01 Jan 1970 00:00:00 +0000","Mon, 29 Feb 2100 00:00:00 +0000",
                     "Thu, 01 Jan 1970 24:00:00 +0000","Thu, 01 Jan 1970 00:00:00 -0000",
                     "Thu, 01 Jan 1970 00:00:00 +0000\0"):
            obj=m.decode(original);obj["date"]=date;path.write_bytes(m.encode(obj))
            self.call(m.CAND,"show",d["id"],code=1)
        path.write_bytes(original)
        self.assertEqual(self.call(m.CAND,"show",d["id"]),self.call(m.REF,"show",d["id"]))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    args=ap.parse_args()
    m.REF,m.CAND=(p.resolve(strict=True) for p in (args.reference,args.candidate))
    if m.REF==m.CAND:ap.error("Use distinct implementations.")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CPreparationContract))
    raise SystemExit(not result.wasSuccessful())
