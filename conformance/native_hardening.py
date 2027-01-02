#!/usr/bin/env python3
"""Extended actual native CLI acceptance; only disposable synthetic inboxes.

This complements, not replaces, local_protocol.py. Run under both normal
and sanitizer builds on each native architecture. No real inbox/provider.
"""
import argparse
import concurrent.futures
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import resource
import signal
import stat
import subprocess
import tempfile
import time
import unittest
import uuid

REFERENCE = CLIENT = PEER = None
BODY = b"synthetic reviewed request"
REPLY = b"synthetic reply"
FILE_LIMIT = 6*65536+4096
FLAGS = {"remote_delivery": False, "automatic_wake": False, "authenticated_reply": False}


def canonical(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode("ascii")


def strict(raw):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate output key")
            out[key] = value
        return out
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))


class NativeHardening(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dot-cli-native-hardening-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inbox = self.root/"inbox"
        self.env = {"PATH":"/usr/bin:/bin", "HOME":str(self.root),
                    "XDG_STATE_HOME":str(self.root), "LC_ALL":"C.UTF-8",
                    "PYTHONDONTWRITEBYTECODE":"1",
                    "ASAN_OPTIONS":"detect_leaks=1:halt_on_error=1",
                    "UBSAN_OPTIONS":"halt_on_error=1"}
        self.call(REFERENCE, "init")

    def command(self, impl, *args, inbox=None):
        return [str(impl),"--json","local","--inbox",str(inbox or self.inbox),*args]

    def run_cli(self, impl, *args, body=b"", inbox=None, preexec_fn=None, timeout=12):
        return subprocess.run(self.command(impl,*args,inbox=inbox),input=body,
                              capture_output=True,cwd=self.root,env=self.env,
                              timeout=timeout, preexec_fn=preexec_fn)

    def check_result(self, result, code):
        self.assertEqual(result.returncode,code,result.stderr[:300])
        self.assertLessEqual(len(result.stdout),FILE_LIMIT+2)
        self.assertLessEqual(len(result.stderr),4096)
        output=result.stderr if code==1 else result.stdout
        self.assertTrue(output.endswith(b"\n"))
        self.assertTrue(all(32<=b<127 for b in output[:-1]),"raw terminal control/non-ASCII output")
        obj=strict(output)
        if code==1:
            self.assertEqual(set(obj),{"error","transport"})
            self.assertFalse(result.stdout);self.assertIsInstance(obj["error"],str)
        else:
            self.assertFalse(result.stderr);self.assertIs(type(obj["schema"]),int)
            self.assertEqual(obj["schema"],1)
            for key,val in FLAGS.items():self.assertIs(obj[key],val)
        self.assertEqual(obj["transport"],"local-manual")
        return obj

    def call(self,impl,*args,body=b"",code=0,inbox=None):
        return self.check_result(self.run_cli(impl,*args,body=body,inbox=inbox),code)

    def rid(self,body=BODY,submit=False):
        d=self.call(REFERENCE,"draft",body=body)
        rid=d["id"]
        p=self.inbox/(rid+".draft.json")
        data=strict(p.read_bytes())
        self.assertEqual(data["digest"],hashlib.sha256(bytes.fromhex(data["salt"])+body).hexdigest())
        if submit:self.call(REFERENCE,"submit",rid,"--confirm",body=body)
        return rid,data["digest"]

    def record(self,rid,kind):
        return self.inbox/(rid+"."+kind+".json")

    def snapshot(self):
        result={}
        for p in self.inbox.iterdir():
            s=p.lstat()
            data=p.read_bytes() if stat.S_ISREG(s.st_mode) else os.readlink(p) if stat.S_ISLNK(s.st_mode) else None
            result[p.name]=(s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns,data)
        return result

    def reject_untouched(self,*args,body=b"",inbox=None):
        before=self.snapshot()
        self.call(CLIENT,*args,body=body,code=1,inbox=inbox)
        self.assertEqual(self.snapshot(),before)

    def test_tampered_draft_count_cannot_publish(self):
        # This is the security invariant, not an imitation of the historical
        # Python bug where digest alone was compared before writing.
        for count in (1,len(BODY)+1,65536):
            rid,_=self.rid()
            p=self.record(rid,"draft")
            obj=strict(p.read_bytes());obj["bytes"]=count;p.write_bytes(canonical(obj))
            self.reject_untouched("submit",rid,"--confirm",body=BODY)
            self.assertFalse(self.record(rid,"request").exists())

    def test_canonical_malformed_corpus(self):
        rid,digest=self.rid(submit=True)
        p=self.record(rid,"request");original=p.read_bytes();obj=strict(original)
        variants=[b"",b"\xff",b"null\n",b"[]\n",b"{}\n",original.rstrip(b"\n"),b" "+original,
                  original.replace(b'"schema":1',b'"schema":true'),original.replace(b'"schema":1',b'"schema":1.0'),
                  original.replace(b'"schema":1',b'"schema":1,"schema":1'),original+b'{}\n',
                  json.dumps(obj,ensure_ascii=False).encode()+b"\n",b'{"a":'+b'['*1500+b'0'+b']'*1500+b'}\n',
                  b"x"*(FILE_LIMIT+1)]
        for key,value in (("schema",2),("id",str(uuid.uuid4())),("id",rid+"\0"),
                          ("request_digest",digest.upper()),("request_digest","0"*64),
                          ("request_digest",digest+"\0"),("body",""),("body",True),("body",{"x":1}),
                          ("body","x"*65537),("kind","reply"),("extra",None)):
            variants.append(canonical({**obj,key:value}))
        # Deterministic mutation corpus of the real canonical envelope. Every
        # bit flip changes bytes; never assume syntactically malformed equals
        # invalid without checking the reference or exact field invariants.
        rng=random.Random(0xD07C11)
        for _ in range(48):
            candidate=bytearray(original)
            offset=rng.randrange(len(candidate))
            candidate[offset]^=1<<rng.randrange(8)
            variants.append(bytes(candidate))
        for raw in variants:
            with self.subTest(size=len(raw),digest=hashlib.sha256(raw).hexdigest()[:12]):
                p.write_bytes(raw)
                self.reject_untouched("read",rid)
        p.write_bytes(original)
        self.assertEqual(self.call(CLIENT,"read",rid)["request"].encode(),BODY)

    def test_state_conflicts_and_replay(self):
        rid,digest=self.rid(submit=True)
        denied=self.record(rid,"denied")
        denied.write_bytes(canonical({"schema":1,"id":rid,"kind":"denied","request_digest":digest}));denied.chmod(0o600)
        self.reject_untouched("show",rid)
        self.reject_untouched("reply",rid,"--request-digest",digest,"--confirm",body=REPLY)
        denied.unlink()
        self.call(CLIENT,"reply",rid,"--request-digest",digest,"--confirm",body=REPLY)
        snapshot=self.snapshot()
        self.call(CLIENT,"reply",rid,"--request-digest",digest,"--confirm",body=REPLY)
        self.assertEqual(self.snapshot(),snapshot)
        self.reject_untouched("reply",rid,"--request-digest",digest,"--confirm",body=b"conflict")
        self.reject_untouched("reply",rid,"--request-digest",digest,body=REPLY)

    def test_concurrent_conflicting_reply_exact_winner(self):
        rid,digest=self.rid(submit=True)
        args=("reply",rid,"--request-digest",digest,"--confirm")
        bodies=(b"synthetic winner A",b"synthetic winner B")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(self.run_cli,CLIENT,*args,body=bodies[0])
            f2=pool.submit(self.run_cli,PEER,*args,body=bodies[1])
            results=(f1.result(),f2.result())
        self.assertEqual(sorted(r.returncode for r in results),[0,1])
        winner=next(i for i,result in enumerate(results) if result.returncode==0)
        for result in results:self.check_result(result,result.returncode)
        raw=self.record(rid,"reply").read_bytes()
        obj=strict(raw)
        self.assertEqual(raw,canonical(obj))
        self.assertEqual(obj["body"].encode(),bodies[winner])
        self.assertEqual(obj["body_digest"],hashlib.sha256(bodies[winner]).hexdigest())
        self.assertEqual(self.record(rid,"reply").stat().st_nlink,1)
        self.assertFalse(any(p.name.startswith(".pending-") for p in self.inbox.iterdir()))
        self.reject_untouched(*args,body=bodies[1-winner])

    def wait_held_inbox(self, child):
        # Observe an actual directory descriptor in the child, not merely
        # elapsed time. The parent holds the exclusive lock throughout.
        deadline=time.monotonic()+1.5
        while time.monotonic()<deadline and child.poll() is None:
            try:
                for descriptor in Path(f"/proc/{child.pid}/fd").iterdir():
                    try:
                        if os.readlink(descriptor)==str(self.inbox):
                            self.assertIsNone(child.poll(),"child exited before lock witness")
                            return
                    except FileNotFoundError:pass
            except FileNotFoundError:pass
            time.sleep(.01)
        self.fail("actual live child did not hold original inbox descriptor")

    def test_lock_timeout_and_interruption(self):
        rid,_=self.rid()
        before=self.snapshot()
        locked=os.open(self.inbox,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(locked,fcntl.LOCK_EX)
            start=time.monotonic()
            self.call(CLIENT,"show",rid,code=1)
            elapsed=time.monotonic()-start
            self.assertGreaterEqual(elapsed,1.8);self.assertLess(elapsed,8)
            child=subprocess.Popen(self.command(CLIENT,"show",rid),cwd=self.root,env=self.env,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                self.wait_held_inbox(child)
                self.assertIsNone(child.poll())
                child.terminate();child.communicate(timeout=5)
                self.assertEqual(child.returncode,-signal.SIGTERM)
            finally:
                if child.poll() is None:child.kill();child.communicate(timeout=5)
        finally:os.close(locked)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.call(CLIENT,"show",rid)["state"],"draft")

    def test_directory_descriptor_retains_identity_after_rename(self):
        # Simulated same-UID path change demonstrates anchored descriptor
        # semantics, not a claim to resist arbitrary malicious same-UID code.
        rid,_=self.rid()
        outside=self.root/"outside";outside.mkdir(mode=0o700)
        sentinel=outside/"sentinel";sentinel.write_bytes(b"untouched")
        moved=self.root/"held-original"
        locked=os.open(self.inbox,os.O_RDONLY|os.O_DIRECTORY)
        child=None
        try:
            fcntl.flock(locked,fcntl.LOCK_EX)
            child=subprocess.Popen(self.command(CLIENT,"show",rid),cwd=self.root,env=self.env,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.wait_held_inbox(child)
            self.inbox.rename(moved);self.inbox.symlink_to(outside,target_is_directory=True)
            fcntl.flock(locked,fcntl.LOCK_UN)
            out,err=child.communicate(timeout=5)
            actual=self.check_result(subprocess.CompletedProcess([],child.returncode,out,err),0)
            self.assertEqual(actual["id"],rid);self.assertEqual(sentinel.read_bytes(),b"untouched")
            self.assertEqual(list(outside.iterdir()),[sentinel])
        finally:
            if child is not None and child.poll() is None:child.kill();child.communicate(timeout=5)
            os.close(locked)
            if self.inbox.is_symlink():self.inbox.unlink()
            if moved.exists():moved.rename(self.inbox)
        self.assertEqual(self.call(CLIENT,"show",rid)["state"],"draft")

    def test_failed_write_does_not_publish_partial_envelope(self):
        rid,_=self.rid()
        before=self.snapshot()
        def limit_file():
            resource.setrlimit(resource.RLIMIT_FSIZE,(32,32))
            signal.signal(signal.SIGXFSZ,signal.SIG_IGN)
        result=self.run_cli(CLIENT,"submit",rid,"--confirm",body=BODY,preexec_fn=limit_file)
        self.check_result(result,1)
        self.assertEqual(self.snapshot(),before)
        self.assertFalse(self.record(rid,"request").exists())
        self.assertFalse(any(p.name.startswith(".pending-") for p in self.inbox.iterdir()))

    def test_terminal_and_unicode_exact_bytes(self):
        # C0, DEL, C1, bidi, Unicode line/paragraph separator, literal
        # backslashes, non-BMP, combining sequences: preserve data in safe JSON.
        text="".join(chr(n) for n in range(32))+"\x7f"+"".join(chr(n) for n in range(128,160))+"\u202e\u2028\u2029\\u0041😀e\u0301"
        body=text.encode()
        draft=self.call(CLIENT,"draft",body=body);rid=draft["id"]
        self.assertEqual(draft["preview"].encode(),body)
        self.call(PEER,"submit",rid,"--confirm",body=body)
        real=self.call(REFERENCE,"read",rid)
        self.assertEqual(real["request"].encode(),body)
        raw=self.record(rid,"request").read_bytes()
        self.assertEqual(raw,canonical(strict(raw)))
        self.assertTrue(all(32<=b<127 for b in raw[:-1]))

    def test_strict_cli_and_file_bounds(self):
        rid,digest=self.rid(submit=True)
        for args in (("follow",rid,"--seconds","+-0"),("follow",rid,"--seconds","0","--seconds","1"),
                     ("reply",rid,"--request-digest",digest,"--confirm","--confirm"),
                     ("reply",rid,"--request-digest",digest,"--request-digest",digest,"--confirm"),
                     ("show",rid,"--confirm"),("read","../x"),("show",rid.upper())):
            self.reject_untouched(*args,body=REPLY)
        for body in (b"",b"\xc0\x80",b"\xed\xa0\x80",b"x"*65537):
            self.reject_untouched("draft",body=body)
        self.assertEqual(self.call(CLIENT,"follow",rid,"--seconds","0",code=2)["state"],"awaiting_manual_reply")
        # Malformed argv is untrusted too. Both terminal and JSON modes
        # must fail without echoing either raw or escaped diagnostic input.
        marker="SYNTHETIC_ARGV_SECRET_\x1b[31m\u0085\u202e"
        for machine in (False,True):
            for args in ((marker,),("local","--inbox",str(self.inbox),marker),
                         ("local","--inbox",str(self.inbox),"show",marker),
                         ("local","--inbox",str(self.inbox),"show",rid,marker),
                         ("local","--inbox",marker,"show",rid)):
                before=self.snapshot()
                command=[str(CLIENT),*(["--json"] if machine else []),*args]
                outcome=subprocess.run(command,input=b"",capture_output=True,cwd=self.root,env=self.env,timeout=12)
                self.check_result(outcome,1)
                self.assertNotIn(b"SYNTHETIC_ARGV_SECRET",outcome.stdout+outcome.stderr)
                self.assertEqual(self.snapshot(),before)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--reference",type=Path,required=True)
    parser.add_argument("--candidate",type=Path,required=True)
    parser.add_argument("--peer",type=Path,required=True)
    args=parser.parse_args()
    REFERENCE,CLIENT,PEER=(p.resolve(strict=True) for p in (args.reference,args.candidate,args.peer))
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(NativeHardening)
    sys_result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not sys_result.wasSuccessful())
