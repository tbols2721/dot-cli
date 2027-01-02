#!/usr/bin/env python3
"""Scoped native C selected-Sent contract. Retain independent Sent gates after reply intake."""
import argparse
import fcntl
import os
from pathlib import Path
import resource
import random
import signal
import subprocess
import time
import unittest

import mail_protocol as m
from mail_sent_binding import SentBindingContract as Shared


class CSentContract(unittest.TestCase):
    setUp=Shared.setUp
    call=Shared.call
    path=Shared.path
    inventory=Shared.inventory
    record=Shared.record
    draft=Shared.draft
    prepare=Shared.prepare
    prepared=Shared.prepared
    inspect_pair=Shared.inspect_pair
    bind_pair=Shared.bind_pair
    test_bidirectional_sent_record_and_python_reply=Shared.test_bidirectional_sent_record_and_python_reply
    test_supported_wire_variants_and_exact_body=Shared.test_supported_wire_variants_and_exact_body
    test_shared_refusal_and_no_overwrite=Shared.test_shared_refusal_and_no_overwrite
    test_strict_subset_and_safe_terminal=Shared.test_strict_subset_and_safe_terminal
    test_existing_state_and_tampered_records=Shared.test_existing_state_and_tampered_records
    test_finite_body_mutation_contract=Shared.test_finite_body_mutation_contract
    test_private_files_concurrency_and_bounds=Shared.test_private_files_concurrency_and_bounds

    def test_capabilities_and_exact_consent_argv(self):
        c=self.call(m.CAND,"capabilities")
        self.assertIs(c["selected_sent_binding"],True)
        self.assertIs(c["prepare_rfc5322"],True)
        self.assertIs(c["selected_reply_import"],True)
        for k in ("mail_client_invocation","email_transport","mailbox_access","automatic_send","direct_dot_api"):
            self.assertIs(c[k],False)
        p=self.prepared();rid=p["id"];raw=m.selected(p,sent=True);before=self.inventory()
        for action in ("inspect-reply","import-reply","send","mailbox","login"):
            self.call(m.CAND,action,rid,body=raw,code=1)
        for args in (
            ("bind-sent",rid,"--source-digest",m.digest(raw)),
            ("bind-sent",rid,"--confirm"),
            ("bind-sent",rid,"--source-digest",m.digest(raw),"--confirm","--confirm"),
            ("bind-sent",rid,"--source-digest",m.digest(raw),"--source-digest",m.digest(raw),"--confirm"),
            ("bind-sent",rid,"--source-digest","0"*64,"--confirm"),
            ("inspect-sent",rid,"--confirm"),
            ("inspect-sent",rid,"--source-digest",m.digest(raw))):
            self.call(m.CAND,*args,body=raw,code=1)
        self.assertEqual(self.inventory(),before)

    def test_exact_header_bounds_and_folding(self):
        p=self.prepared();rid=p["id"];raw=m.selected(p,sent=True)
        header,payload=raw.split(b"\r\n\r\n",1)
        fields=header.split(b"\r\n");self.assertEqual(len(fields),7)
        def construct(lines):
            return b"\r\n".join(lines)+b"\r\n\r\n"+payload
        # Actual 998-byte physical line, 64 fields, 128 physical lines.
        line=b"X-Trace: "+b"x"*(998-9)
        self.inspect_pair(p,construct(fields+[line]))
        many=fields+[b"X-Trace: x"]*(64-len(fields))
        self.inspect_pair(p,construct(many))
        folded=fields+[b"X-Trace: x"]+[b" more"]*(128-len(fields)-1)
        self.inspect_pair(p,construct(folded))
        # Build exact normalized header length 16,384 with bounded lines.
        sized=list(fields)
        while len(b"\n".join(sized))+999<=16384:
            sized.append(line)
        remaining=16384-len(b"\n".join(sized))
        self.assertGreaterEqual(remaining,10)
        sized.append(b"X-T: "+b"x"*(remaining-6))
        self.assertEqual(len(b"\n".join(sized)),16384)
        self.inspect_pair(p,construct(sized))
        self.inspect_pair(p,construct(fields).replace(b"\r\n",b"\n"))
        before=self.inventory()
        for bad in (
            construct(fields+[line+b"x"]),
            construct(many+[b"X-Trace: x"]),
            construct(folded+[b" more"]),
            construct(sized[:-1]+[sized[-1]+b"x"]),
            construct(fields+[b"X-Trace: \x00"]),
            construct(fields+[b"X-Trace: \x7f"]),
            construct(fields+[b"X-Trace: \xff"]),
            construct([b" orphan"]+fields),
            construct(fields+[b"Message-ID : <wrong@example.invalid>"]),
            construct(fields+[b"rEsEnT-dAtE: arbitrary"]),
            construct(fields+[b"References: <x@example.invalid>"])):
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-sent",rid,body=bad,code=1)
            self.assertEqual(self.inventory(),before)

    def test_encoding_canonical_and_trailing_bytes(self):
        # A one-byte body may coincidentally occur in JSON metadata; verify
        # the body field is absent instead of searching raw metadata for "a".
        d=self.call(m.REF,"draft","--from",m.OWNER,"--to",m.DOT,body=b"a")
        self.assertNotIn("body",m.decode(self.path(d["id"],"draft").read_bytes()))
        p=self.prepare(d,m.REF,"a");rid=p["id"];raw=m.selected(p,sent=True,text="a")
        basic=raw.split(b"\r\n\r\n",1)[0]+b"\r\n\r\n"
        self.inspect_pair(p,basic+b"YQ==\r\n")
        self.inspect_pair(p,m.selected(p,sent=True,text="a\n"))
        before=self.inventory()
        for suffix in (b"YR==\r\n",b"YQ=A\r\n",b"YQ==YQ==\r\n",b"Y Q==\r\n",b"YQ=\r\n",
                       b"====\r\n",b"YQ==\x00\r\n",b"YQ==\r\ntrailing\r\n",b"/w==\r\n"):
            for impl in (m.REF,m.CAND):
                self.call(impl,"inspect-sent",rid,body=basic+suffix,code=1)
        q=m.selected(p,sent=True,text="",cte="quoted-printable")
        self.inspect_pair(p,q+b"=61")
        self.inspect_pair(p,q+b"=\r\n=61")
        for bad in (q+b"=6a",q+b"=61=0d",q+b"=",q+b"=0D",q+b"\x80",
                    m.selected(p,sent=True,text="a\n\n"),
                    m.selected(p,sent=True,text="a\x00"),
                    m.selected(p,sent=True,text="a",overrides={"Content-Type":"text/plain; charset=\"utf-8"}),
                    m.selected(p,sent=True,text="a",overrides={"Content-Type":"text/plain; charset=utf-8; charset=utf-8"})):
            self.call(m.CAND,"inspect-sent",rid,body=bad,code=1)
        self.assertEqual(self.inventory(),before)
        # Complete prepared text is required; arbitrary appended RFC
        # message cannot be mistaken for the single selected message.
        raw_plain=m.selected(p,sent=True,text="a",cte="7bit")
        for impl in (m.REF,m.CAND):
            self.call(impl,"inspect-sent",rid,body=raw_plain+b"\r\n"+raw_plain,code=1)
        self.assertEqual(self.inventory(),before)

    def test_finite_raw_differential(self):
        p=self.prepared();rid=p["id"];base=m.selected(p,sent=True)
        before=self.inventory()
        cases=[base,m.selected(p,sent=True,extra=(("X-Trace","one"),)),
               m.selected(p,sent=True,text=m.BODY+"\n"),
               base.replace(b"\r\n",b"\n"),m.selected(p,sent=True,overrides={"From":"Owner <"+m.OWNER+">"})]
        rng=random.Random(70314)
        alphabet=b"ABCxyz012 :;=<>@\r\n\x00\x7f\xff"
        for i in range(96):
            at=rng.randrange(len(base));token=bytes([alphabet[rng.randrange(len(alphabet))]])
            if i%3==0: altered=base[:at]+token+base[at+1:]
            elif i%3==1: altered=base[:at]+token+base[at:]
            else: altered=base[:at]+base[at+1:]
            cases.append(altered)
        env={"PATH":"/usr/bin:/bin","HOME":str(self.root),"XDG_STATE_HOME":str(self.root),
             "LC_ALL":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
        accepted=refused=stricter=0
        for raw in cases:
            observations=[]
            for impl in (m.REF,m.CAND):
                cmd=[str(impl),"--json","mail","--outbox",str(self.box),"inspect-sent",rid]
                result=subprocess.run(cmd,input=raw,capture_output=True,cwd=self.root,env=env,timeout=10)
                self.assertIn(result.returncode,(0,1))
                stream=result.stdout if result.returncode==0 else result.stderr
                self.assertTrue(stream.isascii() and all(32<=b<=126 for b in stream.rstrip(b"\n")))
                value=m.decode(stream)
                if result.returncode==0:
                    self.assertEqual(result.stderr,b"")
                    self.assertIs(value["authenticated_reply"],False)
                    observations.append(value)
                else:
                    self.assertEqual(result.stdout,b"")
                    observations.append(None)
            ref,got=observations
            if got is not None:
                self.assertIsNotNone(ref,"Unexplained native-only acceptance")
                self.assertEqual(got,ref);accepted+=1
            elif ref is None:refused+=1
            else:stricter+=1
            self.assertEqual(self.inventory(),before)
        self.assertEqual(accepted+refused+stricter,len(cases))
        self.assertGreaterEqual(accepted,5)
        self.assertGreater(refused,0)
        print(f"Finite synthetic raw cases: {len(cases)}, exact accepts {accepted}, shared refusals {refused}, stricter C refusals {stricter}, native-only accepts 0")

    def test_native_prepare_bind_and_binding_faults(self):
        p=self.prepare(self.draft(m.CAND),m.CAND);rid=p["id"]
        raw=m.selected(p,sent=True,text=m.BODY+"\n")
        preview=self.inspect_pair(p,raw)
        self.assertEqual(preview["source_digest"],m.digest(raw))
        self.assertEqual(preview["body_digest"],m.digest(m.BODY.encode()))
        args=("bind-sent",rid,"--source-digest",preview["source_digest"],"--confirm")
        before=self.inventory()
        lock=os.open(self.box,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            start=time.monotonic()
            self.call(m.CAND,*args,body=raw,code=1)
            self.assertGreaterEqual(time.monotonic()-start,1.8)
            self.assertLess(time.monotonic()-start,7)
            self.assertEqual(self.inventory(),before)
        finally:os.close(lock)
        def limit():
            resource.setrlimit(resource.RLIMIT_FSIZE,(32,32))
            signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
        cmd=[str(m.CAND),"--json","mail","--outbox",str(self.box),*args]
        env={"PATH":"/usr/bin:/bin","HOME":str(self.root),"XDG_STATE_HOME":str(self.root),
             "LC_ALL":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"}
        r=subprocess.run(cmd,input=raw,capture_output=True,cwd=self.root,env=env,timeout=10,preexec_fn=limit)
        self.assertEqual(r.returncode,1);self.assertEqual(r.stdout,b"")
        self.assertEqual(self.inventory(),before)
        bound=self.bind_pair(p,raw,m.CAND)
        self.assertEqual(self.call(m.REF,"show",rid),bound)
        reply=m.selected(bound)
        result=self.call(m.REF,"import-reply",rid,"--source-digest",m.digest(reply),"--confirm",body=reply)
        self.assertEqual(self.call(m.CAND,"show",rid),result)
        before=self.inventory()
        self.assertEqual(self.call(m.CAND,*args,body=raw),result)
        self.assertEqual(self.inventory(),before)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    a=ap.parse_args()
    m.REF,m.CAND=(p.resolve(strict=True) for p in (a.reference,a.candidate))
    if m.REF==m.CAND:ap.error("Use distinct implementations.")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CSentContract))
    raise SystemExit(not result.wasSuccessful())
