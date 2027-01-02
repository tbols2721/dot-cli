#!/usr/bin/env python3
"""Independent finite conformance harness for the Python reference and native clients."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import unittest
import uuid

REFERENCE = CANDIDATE = None
BODY = "Synthetic fixture: café, π, 😀, \\ and controls\n\x1b\x07\x7f".encode()
ANSWER = "Synthetic fixture answer, α 😀\n\x1b\x07".encode()
FLAGS = {"remote_delivery": False, "automatic_wake": False, "authenticated_reply": False}


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def env(temp):
    # Deliberately do not inherit credential/token environment or real user config.
    return {"PATH": "/usr/bin:/bin", "HOME": str(temp), "XDG_STATE_HOME": str(temp),
            "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}


class Contract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dot-cli-contract-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inbox = self.root / "inbox"
        self.call(CANDIDATE, "init")

    def cmd(self, implementation, *args, inbox=None):
        return [str(implementation), "--json", "local", "--inbox",
                str(inbox or self.inbox), *args]

    def call(self, implementation, *args, body=b"", code=0, inbox=None):
        result = subprocess.run(self.cmd(implementation,*args,inbox=inbox),
                                input=body, capture_output=True, cwd=self.root,
                                env=env(self.root), timeout=9)
        self.assertEqual(result.returncode,code,(args,result.stderr[:300]))
        stream = result.stderr if code == 1 else result.stdout
        self.assertNotIn(b"\x1b",stream)
        parsed = json.loads(stream)
        self.assertEqual(parsed["transport"],"local-manual")
        if code != 1:
            self.assertIs(type(parsed["schema"]),int)
            self.assertEqual(parsed["schema"],1)
            for k,v in FLAGS.items():
                self.assertIs(parsed[k],v)
        else:
            self.assertIsInstance(parsed["error"],str)
            self.assertFalse(result.stdout)
        return parsed

    def path(self, rid, kind):
        return self.inbox / (rid+"."+kind+".json")

    def inspect(self, rid, kind):
        p = self.path(rid,kind)
        raw = p.read_bytes()
        obj = json.loads(raw)
        self.assertEqual(raw,canonical(obj))
        self.assertEqual(p.stat().st_mode & 0o777,0o600)
        self.assertEqual(p.stat().st_nlink,1)
        self.assertEqual(obj["id"],rid)
        self.assertEqual(obj["kind"],kind)
        return obj

    def draft(self, impl=None, body=BODY):
        impl = CANDIDATE if impl is None else impl
        v = self.call(impl,"draft",body=body)
        rid=v["id"];self.assertEqual(str(uuid.UUID(rid)),rid)
        self.assertEqual(uuid.UUID(rid).version,4)
        self.assertEqual(v["preview"].encode(),body)
        d=self.inspect(rid,"draft")
        self.assertEqual(set(d),{"id","kind","schema","salt","digest","bytes"})
        self.assertEqual(d["bytes"],len(body));self.assertRegex(d["salt"],r"^[a-f0-9]{32}$")
        self.assertEqual(d["digest"],hashlib.sha256(bytes.fromhex(d["salt"])+body).hexdigest())
        return rid,d["digest"]

    def submit(self, impl, rid, body=BODY):
        result=self.call(impl,"submit",rid,"--confirm",body=body)
        self.assertEqual(result["state"],"awaiting_manual_reply")
        req=self.inspect(rid,"request");self.assertEqual(req["body"].encode(),body)
        return result["request_digest"]

    def both_ready(self):
        rid,digest=self.draft(REFERENCE)
        self.assertEqual(self.submit(CANDIDATE,rid),digest)
        return rid,digest

    def test_capabilities(self):
        for impl in (REFERENCE,CANDIDATE):
            p=subprocess.run([str(impl),"--json","capabilities"],capture_output=True,
                             cwd=self.root,env=env(self.root),timeout=9,check=True)
            data=json.loads(p.stdout)
            for key,v in {"local_manual":True,"local_manual_requires_connected_computer_and_explicit_chat":True,
                          "direct_dot_api":False,"automatic_wake":False,"email_transport":False,
                          "codex_transport":False,"account_history_import":False}.items():
                self.assertIs(data[key],v)
            # Mock behavior remains Python reference only; native prototypes
            # must not claim a mock adapter if they did not implement it.
            self.assertIsInstance(data["mock"],bool)

    def test_bidirectional_cross_implementation_roundtrip(self):
        for draft_impl, submit_impl, read_impl, reply_impl, follow_impl in (
            (REFERENCE,CANDIDATE,REFERENCE,CANDIDATE,REFERENCE),
            (CANDIDATE,REFERENCE,CANDIDATE,REFERENCE,CANDIDATE)):
            rid,digest=self.draft(draft_impl)
            self.assertEqual(self.submit(submit_impl,rid),digest)
            self.assertEqual(self.call(read_impl,"read",rid)["request"].encode(),BODY)
            self.assertEqual(self.call(follow_impl,"follow",rid,"--seconds","0",code=2)["state"],"awaiting_manual_reply")
            args=("reply",rid,"--request-digest",digest,"--confirm")
            self.call(reply_impl,*args,body=ANSWER)
            before=self.path(rid,"reply").stat()
            data=self.path(rid,"reply").read_bytes()
            other=REFERENCE if reply_impl==CANDIDATE else CANDIDATE
            self.call(other,*args,body=ANSWER)
            q=self.inspect(rid,"reply")
            self.assertEqual(q["body_digest"],hashlib.sha256(ANSWER).hexdigest())
            after=self.path(rid,"reply").stat()
            self.assertEqual((before.st_ino,before.st_mtime_ns,before.st_ctime_ns,data),
                             (after.st_ino,after.st_mtime_ns,after.st_ctime_ns,self.path(rid,"reply").read_bytes()))
            self.call(other,*args,body=b"changed",code=1)
            a=self.call(follow_impl,"follow",rid,"--seconds","0")
            b=self.call(reply_impl,"show",rid)
            self.assertEqual(a,b);self.assertEqual(a["reply"].encode(),ANSWER)
            self.assertEqual(a["request_digest"],digest)

    def test_review_denial_and_correlation(self):
        rid,digest=self.draft()
        self.call(CANDIDATE,"submit",rid,body=BODY,code=1)
        self.call(CANDIDATE,"submit",rid,"--confirm",body=b"wrong",code=1)
        self.call(CANDIDATE,"read",rid,code=1)
        self.assertFalse(self.path(rid,"request").exists())
        self.call(CANDIDATE,"deny",rid)
        self.assertEqual(self.call(REFERENCE,"show",rid)["state"],"denied")
        self.call(CANDIDATE,"submit",rid,"--confirm",body=BODY,code=1)
        rid,digest=self.both_ready()
        self.call(CANDIDATE,"deny",rid,code=1)
        self.call(CANDIDATE,"reply",rid,"--request-digest","0"*64,"--confirm",body=ANSWER,code=1)
        self.call(CANDIDATE,"reply",rid,"--request-digest",digest,body=ANSWER,code=1)
        self.assertFalse(self.path(rid,"reply").exists())

    def test_malformed_and_tampered(self):
        for raw in (b'null\n',b'[]\n',b'{}\n',b'{"schema":1,"schema":2}\n',
                    b'{"schema":true}\n',b'\xff',b' '*400000):
            rid,digest=self.both_ready()
            path=self.path(rid,"reply");path.write_bytes(raw);path.chmod(0o600)
            self.call(CANDIDATE,"show",rid,code=1)
        for key,value in (("schema",True),("schema",2),("body","modified"),
                          ("id",str(uuid.uuid4())),("extra","unexpected")):
            rid,_=self.both_ready()
            path=self.path(rid,"request");obj=json.loads(path.read_bytes());obj[key]=value
            path.write_bytes(canonical(obj));self.call(CANDIDATE,"read",rid,code=1)
        rid,digest=self.both_ready()
        self.call(REFERENCE,"reply",rid,"--request-digest",digest,"--confirm",body=ANSWER)
        p=self.path(rid,"reply");obj=json.loads(p.read_bytes());obj["body"]="changed";p.write_bytes(canonical(obj))
        self.call(CANDIDATE,"show",rid,code=1)

    def test_tampered_draft_count_before_publication(self):
        for impl in (REFERENCE, CANDIDATE):
            for delta in (-1, 1):
                rid, _ = self.draft(impl)
                path = self.path(rid, "draft")
                obj = self.inspect(rid, "draft")
                obj["bytes"] += delta
                raw = canonical(obj)
                path.write_bytes(raw)
                before = path.stat()
                self.call(impl, "submit", rid, "--confirm", body=BODY, code=1)
                self.assertFalse(self.path(rid, "request").exists())
                after = path.stat()
                self.assertEqual(path.read_bytes(), raw)
                self.assertEqual((before.st_ino, before.st_mtime_ns, before.st_ctime_ns),
                                 (after.st_ino, after.st_mtime_ns, after.st_ctime_ns))

    def test_inbox_and_file_boundaries(self):
        target=self.root/"outside";target.write_bytes(b"untouched");target.chmod(0o600)
        for make in (lambda p:p.symlink_to(target),lambda p:os.link(target,p),lambda p:os.mkfifo(p,0o600)):
            rid,_=self.both_ready();make(self.path(rid,"reply"))
            self.call(CANDIDATE,"show",rid,code=1)
        rid,_=self.both_ready();self.path(rid,"request").chmod(0o644)
        self.call(CANDIDATE,"read",rid,code=1);self.assertEqual(target.read_bytes(),b"untouched")
        outside=self.root/"outside-dir";outside.mkdir();outside.chmod(0o700)
        alias=self.root/"alias";alias.symlink_to(outside,target_is_directory=True)
        self.call(CANDIDATE,"init",inbox=alias/"inbox",code=1)
        self.assertFalse((outside/"inbox").exists())
        outside.chmod(0o777);self.call(CANDIDATE,"init",inbox=outside/"inbox",code=1)
        outside.chmod(0o700);(outside/".git").touch()
        self.call(CANDIDATE,"init",inbox=outside/"inbox",code=1)
        self.call(CANDIDATE,"init",inbox=str(outside)+"/../new",code=1)
        self.call(CANDIDATE,"read","../outside",code=1)
        self.inbox.chmod(0o755);self.call(CANDIDATE,"draft",body=BODY,code=1)

    def test_exact_input_bound(self):
        for raw in (b"",b"\xff",b"x"*65537):
            self.call(CANDIDATE,"draft",body=raw,code=1)
        payload=b"\0"*65536;rid,digest=self.draft(CANDIDATE,payload)
        self.assertEqual(self.submit(CANDIDATE,rid,payload),digest)
        self.assertEqual(self.call(REFERENCE,"read",rid)["request"].encode(),payload)
        self.call(CANDIDATE,"follow",rid,"--seconds","-1",code=1)
        self.call(CANDIDATE,"follow",rid,"--seconds","61",code=1)

    def test_concurrent_identical_reply(self):
        rid,digest=self.both_ready()
        args=("reply",rid,"--request-digest",digest,"--confirm")
        # Seal both inputs in private files before starting processes; both
        # can consume immediately rather than sequential communicate(input).
        p=self.root/"fixture";p.write_bytes(ANSWER);p.chmod(0o600)
        with p.open("rb") as a, p.open("rb") as b:
            processes=[subprocess.Popen(self.cmd(impl,*args),stdin=stream,
                                      stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                      cwd=self.root,env=env(self.root))
                       for impl,stream in ((CANDIDATE,a),(REFERENCE,b))]
            outputs=[]
            for child in processes:
                out,err=child.communicate(timeout=9)
                self.assertEqual(child.returncode,0,err[:300]);outputs.append(json.loads(out))
            self.assertEqual(*outputs)
        self.assertEqual(self.call(CANDIDATE,"show",rid)["reply"].encode(),ANSWER)


def benchmark(repetitions, measure):
    with tempfile.TemporaryDirectory(prefix="dot-cli-bench-") as t:
        root=Path(t);inbox=root/"inbox"
        base=[str(REFERENCE),"--json","local","--inbox",str(inbox)]
        def run(args,body=b""):
            return json.loads(subprocess.run(base+args,input=body,capture_output=True,
                              check=True,env=env(root),cwd=root,timeout=9).stdout)
        run(["init"]);d=run(["draft"],BODY);rid=d["id"]
        s=run(["submit",rid,"--confirm"],BODY)
        run(["reply",rid,"--request-digest",s["request_digest"],"--confirm"],ANSWER)
        results={}
        for name,impl in (("reference",REFERENCE),("candidate",CANDIDATE)):
            for action,args in (("capabilities",["--json","capabilities"]),
                                ("show",["--json","local","--inbox",str(inbox),"show",rid])):
                samples=[]
                for _ in range(repetitions):
                    sample=json.loads(subprocess.run(
                        [str(measure),str(impl),*args],capture_output=True,
                        check=True,env=env(root),cwd=root,timeout=9).stdout)
                    samples.append((sample["wall_ms"],sample["cpu_ms"],sample["peak_rss_kib"]))
                results[name+":"+action]={"runs":repetitions,
                    "median_wall_ms":round(statistics.median(x[0] for x in samples),3),
                    "p95_wall_ms":round(sorted(x[0] for x in samples)[(95*len(samples)+99)//100-1],3),
                    "median_cpu_ms":round(statistics.median(x[1] for x in samples),3),
                    "median_peak_rss_kib":int(statistics.median(x[2] for x in samples))}
        print(json.dumps(results,indent=2))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--reference",type=Path,required=True)
    ap.add_argument("--candidate",type=Path,required=True)
    ap.add_argument("--benchmark",type=int,default=0,help="optional 5–100 repetitions per process")
    ap.add_argument("--measure",type=Path,help="absolute path to compiled conformance/measure.c helper")
    args=ap.parse_args()
    REFERENCE=args.reference.resolve(strict=True);CANDIDATE=args.candidate.resolve(strict=True)
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Contract)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():raise SystemExit(1)
    if args.benchmark:
        if not 5<=args.benchmark<=100:ap.error("benchmark must be 5–100")
        if args.measure is None:ap.error("--benchmark requires compiled --measure helper")
        benchmark(args.benchmark,args.measure.resolve(strict=True))
