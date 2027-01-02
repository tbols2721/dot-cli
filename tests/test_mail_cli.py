import base64
import hashlib
import json
import os
import pty
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from email import policy
from email.parser import BytesParser

CLI = Path(__file__).resolve().parents[1] / "dot-cli"
OWNER = "owner@example.invalid"
DOT = "dot@example.invalid"
TEXT = "Harmless synthetic request: café π 😀.\nAdd 8 and 13."
ANSWER = "Synthetic response: twenty-one.\nNo live mail."
FLAGS = {"remote_delivery": False, "automatic_wake": False, "authenticated_reply": False}


class MailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dot-cli-mail-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.box = self.root / "outbox"
        self.call("init")

    def command(self, *args, outbox=None, as_json=True):
        return [sys.executable, "-B", str(CLI),
                *(["--json"] if as_json else []), "mail", "--outbox",
                str(self.box if outbox is None else outbox), *args]

    def proc(self, *args, body=b"", outbox=None, as_json=True):
        return subprocess.run(self.command(*args, outbox=outbox, as_json=as_json),
                              input=body, capture_output=True, timeout=9,
                              cwd=self.root, env={"PATH": "/usr/bin:/bin",
                                  "HOME": str(self.root), "XDG_STATE_HOME": str(self.root),
                                  "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"})

    def call(self, *args, body=b"", code=0, outbox=None):
        result = self.proc(*args, body=body, outbox=outbox)
        self.assertEqual(result.returncode, code, result.stderr[:300])
        if code == 1:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"synthetic response", result.stderr.lower())
            value = json.loads(result.stderr)
        else:
            self.assertFalse(result.stderr)
            value = json.loads(result.stdout)
            for key, expected in FLAGS.items():
                self.assertIs(value[key], expected)
            self.assertIs(type(value["schema"]), int)
        self.assertEqual(value["transport"], "mail-draft-import")
        return value

    def draft(self, body=TEXT.encode()):
        return self.call("draft", "--from", OWNER, "--to", DOT, body=body)

    def prepare(self, draft=None, body=TEXT.encode()):
        d = self.draft(body) if draft is None else draft
        return self.call("prepare", d["id"], "--request-digest", d["request_digest"],
                         "--confirm", body=body)

    def path(self, record, kind):
        return self.box / (record["id"] + ".mail-" + kind + ".json")

    @staticmethod
    def canonical(data):
        return (json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                + "\n").encode("ascii")

    def reply(self, prepared, content=None, *, headers=None, body=None):
        values = {"From": "Dot <" + DOT + ">", "To": OWNER,
                  "Subject": "Re: " + prepared["subject"],
                  "Message-ID": "<fixture-reply@example.invalid>",
                  "In-Reply-To": prepared["message_id"],
                  "MIME-Version": "1.0",
                  "Content-Type": 'text/plain; charset="utf-8"',
                  "Content-Transfer-Encoding": "base64"}
        if headers:
            values.update(headers)
        prefix = "\r\n".join(k + ": " + v for k, v in values.items() if v is not None)
        if body is None:
            body = base64.encodebytes((ANSWER if content is None else content).encode()).replace(b"\n", b"\r\n")
        return prefix.encode("ascii") + b"\r\n\r\n" + body

    def selected(self, prepared, raw):
        return self.call("inspect-reply", prepared["id"], body=raw)

    def imported(self, prepared, raw, preview=None):
        preview = self.selected(prepared, raw) if preview is None else preview
        return self.call("import-reply", prepared["id"], "--source-digest", preview["source_digest"],
                         "--confirm", body=raw)

    def test_capabilities_and_exact_outbound_message(self):
        caps = self.call("capabilities")
        self.assertTrue(caps["prepare_rfc5322"])
        self.assertTrue(caps["selected_reply_import"])
        for k in ("email_transport", "mailbox_access", "automatic_send", "direct_dot_api"):
            self.assertFalse(caps[k])
        draft = self.draft()
        stored = self.path(draft,"draft").read_bytes()
        self.assertNotIn(b"Harmless synthetic", stored)
        p = self.prepare(draft)
        self.assertEqual(p["state"], "prepared_not_sent")
        out = self.proc("export", p["id"], "--confirm", as_json=False)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(hashlib.sha256(out.stdout).hexdigest(), p["message_digest"])
        eml = BytesParser(policy=policy.default).parsebytes(out.stdout)
        self.assertEqual(eml.get_payload(decode=True), TEXT.replace("\n", "\r\n").encode())
        self.assertEqual(eml["To"], DOT)
        self.assertEqual(eml["From"], OWNER)
        self.assertEqual(eml["Message-ID"], p["message_id"])
        self.assertIsNone(eml["Cc"])
        self.assertIsNone(eml["Bcc"])
        self.assertEqual(self.call("show",p["id"])["state"],"prepared_not_sent")
        self.call("export",p["id"],"--confirm",code=1)  # JSON/raw conflict
        self.call("follow",p["id"],"--seconds","0",code=2)
        self.assertEqual(self.box.stat().st_mode & 0o777, 0o700)
        self.assertTrue(all(f.stat().st_mode & 0o777 == 0o600 for f in self.box.iterdir()))

    def test_review_and_tamper_binds_addresses_body_count_digest(self):
        d = self.draft()
        self.call("prepare",d["id"],"--request-digest",d["request_digest"],body=TEXT.encode(),code=1)
        self.call("prepare",d["id"],"--request-digest","0"*64,"--confirm",body=TEXT.encode(),code=1)
        self.call("prepare",d["id"],"--request-digest",d["request_digest"],"--confirm",body=b"changed",code=1)
        self.assertFalse(self.path(d,"prepared").exists())
        # A canonical same-UID corruption is detectable despite no claim of owner authentication.
        for field, value in (("to","other@example.invalid"),("bytes",len(TEXT.encode())+1),
                             ("from","other@example.invalid")):
            d=self.draft(); path=self.path(d,"draft"); obj=json.loads(path.read_bytes())
            obj[field]=value; path.write_bytes(self.canonical(obj))
            self.call("prepare",d["id"],"--request-digest",d["request_digest"],"--confirm",body=TEXT.encode(),code=1)
            self.assertFalse(self.path(d,"prepared").exists())

    def test_replay_identical_or_conflicting_reply_and_follow(self):
        p=self.prepare(); raw=self.reply(p)
        self.call("deny",p["id"],code=1)
        before=self.path(p,"prepared").stat()
        self.prepare(p)
        self.assertEqual(before.st_ino,self.path(p,"prepared").stat().st_ino)
        preview=self.selected(p,raw)
        self.assertEqual(preview["preview"],ANSWER)
        self.assertEqual(preview["source_digest"],hashlib.sha256(raw).hexdigest())
        self.assertFalse(self.path(p,"reply").exists())
        self.call("import-reply",p["id"],"--source-digest",preview["source_digest"],body=raw,code=1)
        self.call("import-reply",p["id"],"--source-digest",preview["source_digest"],"--confirm",
                  body=self.reply(p,"Different"),code=1)
        result=self.imported(p,raw,preview)
        path=self.path(p,"reply"); before=path.stat(); data=path.read_bytes()
        self.assertEqual(result,self.imported(p,raw,preview))
        after=path.stat()
        self.assertEqual((before.st_ino,before.st_mtime_ns,before.st_ctime_ns,data),
                         (after.st_ino,after.st_mtime_ns,after.st_ctime_ns,path.read_bytes()))
        changed=self.reply(p,"Different")
        v=self.selected(p,changed)
        self.call("import-reply",p["id"],"--source-digest",v["source_digest"],"--confirm",body=changed,code=1)
        self.assertEqual(self.call("show",p["id"])["reply"],ANSWER)
        self.assertEqual(self.call("follow",p["id"])["state"],"reply_imported")
        self.assertEqual({f.name.split(".")[1] for f in self.box.iterdir()},
                         {"mail-draft","mail-prepared","mail-reply"})

    def test_denial_and_unsupported_state(self):
        d=self.draft(); rid=d["id"]
        self.call("inspect-reply",rid,body=b"anything",code=1)
        self.assertEqual(self.call("deny",rid)["state"],"denied")
        self.assertEqual(self.call("deny",rid)["state"],"denied")
        self.call("prepare",rid,"--request-digest",d["request_digest"],"--confirm",body=TEXT.encode(),code=1)
        self.call("show","../outside",code=1)
        self.call("follow",rid,"--seconds","61",code=1)
        self.call("follow",rid,"--seconds","-1",code=1)
        self.assertFalse(self.path(d,"prepared").exists())

    def test_headers_fail_closed_without_write(self):
        p=self.prepare()
        for headers in (
            {"From":"other@example.invalid"}, {"To":"other@example.invalid"},
            {"From":DOT+", other@example.invalid"},
            {"From":"group: "+DOT+";"},
            {"Subject":"Re: some other request"}, {"In-Reply-To":None},
            {"In-Reply-To":"<other@example.invalid>"},
            {"In-Reply-To":p["message_id"]+" <other@example.invalid>"},
            {"Message-ID":p["message_id"]}, {"Message-ID":"not-an-id"},
            {"Cc":"other@example.invalid"}, {"Bcc":"other@example.invalid"},
            {"MIME-Version":"2.0"}, {"Content-Type":"application/octet-stream"},
            {"Content-Disposition":"attachment; filename=x"},
            {"Content-Type":"text/plain; charset=iso-8859-1"},
            {"Content-Transfer-Encoding":"binary"}, {"Content-Type":"text/plain; charset=utf-8; format=flowed"}
        ):
            with self.subTest(headers=headers):
                self.call("inspect-reply",p["id"],body=self.reply(p,headers=headers),code=1)
        raw=self.reply(p)
        for header in (b"From: "+DOT.encode(), b"To: "+OWNER.encode(), b"Subject: Re: "+p["subject"].encode(),
                       b"In-Reply-To: "+p["message_id"].encode(),b"Content-Type: text/plain",
                       b"Message-ID: <duplicate@example.invalid>", b"MIME-Version: 1.0"):
            self.call("inspect-reply",p["id"],body=header+b"\r\n"+raw,code=1)
        self.assertFalse(self.path(p,"reply").exists())

    def test_input_bounds_and_header_injection(self):
        for address in ("a@b", "a@b.invalid\r\nBcc: x@example.invalid",
                        "x <owner@example.invalid>", "a..b@example.invalid",
                        "x@example-.invalid","x@é.invalid", "x,y@example.invalid"):
            self.call("draft","--from",address,"--to",DOT,body=b"test",code=1)
        for raw in (b"",b"\xff",b"x"*65537,b"abc\0def",b"hello\x1b",b"bare\rreturn"):
            self.call("draft","--from",OWNER,"--to",DOT,body=raw,code=1)
        p=self.prepare(body=b"x"*65536)
        self.assertEqual(self.proc("export",p["id"],"--confirm",as_json=False).returncode,0)
        for raw in (b"x"*262145,b"",b"From: "+DOT.encode()+b"\n"+b"x"*17000,
                    self.reply(p).replace(b"\r\n",b"\n",1),
                    b"X-Long: "+b"x"*999+b"\r\n"+self.reply(p)):
            self.call("inspect-reply",p["id"],body=raw,code=1)
        for payload in (b"???",b"Zg=",base64.b64encode(b"\xff"),base64.b64encode(b"x"*65537)):
            self.call("inspect-reply",p["id"],body=self.reply(p,body=payload),code=1)

    def test_plain_encodings_and_multipart_ignores_html(self):
        p=self.prepare()
        plain=self.reply(p,headers={"Content-Transfer-Encoding":"8bit"},body=b"UTF-8: caf\xc3\xa9\r\ntext")
        self.assertEqual(self.selected(p,plain)["preview"],"UTF-8: café\ntext")
        qp=self.reply(p,headers={"Content-Transfer-Encoding":"quoted-printable"},body=b"caf=C3=A9=\r\n next")
        self.assertEqual(self.selected(p,qp)["preview"],"café next")
        self.call("inspect-reply",p["id"],body=self.reply(p,headers={"Content-Transfer-Encoding":"quoted-printable"},body=b"bad=ZZ"),code=1)
        boundary="fixture_b"
        mime= (b"--fixture_b\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nPlain only\r\n"
               b"--fixture_b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
               b"<img src='https://example.invalid/tracker'>Ignored\r\n--fixture_b--\r\n")
        raw=self.reply(p,headers={"Content-Type":'multipart/alternative; boundary="'+boundary+'"',
                                   "Content-Transfer-Encoding":None},body=mime)
        selected=self.selected(p,raw)
        self.assertEqual(selected["preview"],"Plain only")
        self.assertNotIn("tracker",self.imported(p,raw,selected)["reply"])
        self.assertNotIn(b"tracker",self.path(p,"reply").read_bytes())
        for modified in (mime.replace(b"text/html",b"multipart/mixed"),
                         mime.replace(b"text/html",b"text/plain"),
                         mime.replace(b"Content-Type: text/html",b"Content-Disposition: attachment\r\nContent-Type: text/html"),
                         mime.replace(b"--fixture_b--",b"--different--")):
            self.call("inspect-reply",p["id"],body=self.reply(p,headers={"Content-Type":'multipart/alternative; boundary="'+boundary+'"',
                                   "Content-Transfer-Encoding":None},body=modified),code=1)

    def test_concurrent_import_and_actual_terminal_export_refusal(self):
        p=self.prepare(); raw=self.reply(p)
        info=self.selected(p,raw)
        command=("import-reply",p["id"],"--source-digest",info["source_digest"],"--confirm")
        fixture=self.root/"selected.eml";fixture.write_bytes(raw);fixture.chmod(0o600)
        with fixture.open("rb") as a, fixture.open("rb") as b:
            children=[subprocess.Popen(self.command(*command),stdin=stream,
                                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                       cwd=self.root) for stream in (a,b)]
            results=[]
            for child in children:
                out,err=child.communicate(timeout=9)
                self.assertEqual(child.returncode,0,err)
                results.append(json.loads(out))
            self.assertEqual(*results)
        self.assertEqual(len(list(self.box.glob("*.mail-reply.json"))),1)
        master,slave=pty.openpty()
        try:
            child=subprocess.run(self.command("export",p["id"],"--confirm",as_json=False),
                                 stdin=subprocess.DEVNULL,stdout=slave,stderr=subprocess.PIPE,
                                 cwd=self.root,timeout=9)
            self.assertEqual(child.returncode,1)
            self.assertIn(b"nonterminal",child.stderr)
        finally:
            os.close(slave);os.close(master)

    def sent_copy(self, prepared, *, headers=None, body=None):
        values = {"From": "Owner <"+OWNER+">", "To": DOT,
                  "Subject": prepared["subject"], "Message-ID": "<provider-rewritten@example.invalid>",
                  "MIME-Version": "1.0", "Content-Type": "text/plain; charset=utf-8",
                  "Content-Transfer-Encoding": "8bit"}
        values.update(headers or {})
        prefix = "\r\n".join(k+": "+v for k,v in values.items() if v is not None)
        return prefix.encode("ascii")+b"\r\n\r\n"+(
            TEXT.replace("\n","\r\n").encode()+b"\r\n" if body is None else body)

    def bind(self,p,raw,preview=None):
        preview=preview or self.call("inspect-sent",p["id"],body=raw)
        return self.call("bind-sent",p["id"],"--source-digest",preview["source_digest"],"--confirm",body=raw)

    def test_selected_sent_binding_actual_provider_id_and_replay(self):
        p=self.prepare()
        composed=self.call("compose",p["id"])
        self.assertEqual((composed["from"],composed["to"],composed["subject"],composed["body"]),
                         (OWNER,DOT,p["subject"],TEXT))
        raw=self.sent_copy(p)
        preview=self.call("inspect-sent",p["id"],body=raw)
        self.assertEqual(preview["source_digest"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(preview["preview"],TEXT)
        self.assertFalse(self.path(p,"sent-binding").exists())
        self.call("bind-sent",p["id"],"--source-digest",preview["source_digest"],body=raw,code=1)
        self.call("bind-sent",p["id"],"--source-digest","0"*64,"--confirm",body=raw,code=1)
        bound=self.bind(p,raw,preview)
        self.assertEqual(bound["state"],"selected_sent_bound")
        self.assertEqual(bound["generated_message_id"],p["message_id"])
        self.assertEqual(bound["message_id"],"<provider-rewritten@example.invalid>")
        path=self.path(p,"sent-binding"); before=path.stat(),path.read_bytes()
        self.assertEqual(bound,self.bind(p,raw,preview))
        self.assertEqual((before[0].st_ino,before[0].st_mtime_ns,before[1]),
                         (path.stat().st_ino,path.stat().st_mtime_ns,path.read_bytes()))
        self.assertEqual(self.call("show",p["id"]),bound)
        self.call("compose",p["id"],code=1)
        self.call("follow",p["id"],"--seconds","0",code=2)
        self.call("inspect-reply",p["id"],body=self.reply(p),code=1)
        raw_reply=self.reply(bound)
        result=self.imported(bound,raw_reply)
        self.assertEqual(result["reply"],ANSWER)
        self.assertEqual(result["message_id"],bound["message_id"])
        self.assertEqual(self.call("follow",p["id"])["state"],"reply_imported")
        self.assertEqual(self.imported(bound,raw_reply),result)
        self.assertEqual(self.path(p,"reply").stat().st_mode & 0o777,0o600)
        self.assertEqual(json.loads(self.path(p,"reply").read_bytes())["request_message_id"],bound["message_id"])
        self.call("inspect-sent",p["id"],body=self.sent_copy(p,headers={"Message-ID":"<different@example.invalid>"}),code=1)
        self.assertEqual(self.call("show",p["id"]),result)

    def test_selected_sent_negative_and_mime_bounds(self):
        p=self.prepare();raw=self.sent_copy(p)
        for headers in ({"From":DOT},{"To":OWNER},{"Subject":"Wrong"},{"Cc":DOT},{"Bcc":DOT},
                        {"Message-ID":None},{"Message-ID":"<x@dot-cli.invalid>"},
                        {"Sender":DOT},{"Reply-To":DOT},{"In-Reply-To":"<x@example.invalid>"},
                        {"References":"<x@example.invalid>"},{"Resent-To":DOT},
                        {"Content-Type":"multipart/alternative; boundary=b"},
                        {"Content-Disposition":"attachment"}):
            with self.subTest(headers=headers):
                self.call("inspect-sent",p["id"],body=self.sent_copy(p,headers=headers),code=1)
        for data in (b"", b"changed", b"x"*262145, b"\x1b", TEXT.replace("\n","\r\n").encode()+b"\r\n\r\n",
                     b"> "+TEXT.replace("\n","\r\n").encode()):
            self.call("inspect-sent",p["id"],body=self.sent_copy(p,body=data),code=1)
        for header in (b"From: "+OWNER.encode(),b"Message-ID: <dupe@example.invalid>",b"Subject: "+p["subject"].encode()):
            self.call("inspect-sent",p["id"],body=header+b"\r\n"+raw,code=1)
        self.assertFalse(self.path(p,"sent-binding").exists())
        encoded=base64.encodebytes(TEXT.replace("\n","\r\n").encode()).replace(b"\n",b"\r\n")
        preview=self.call("inspect-sent",p["id"],body=self.sent_copy(p,headers={"Content-Transfer-Encoding":"base64"},body=encoded))
        self.assertEqual(preview["preview"],TEXT)
        self.call("bind-sent",p["id"],"--source-digest",preview["source_digest"],"--confirm",body=raw,code=1)
        self.assertFalse(self.path(p,"sent-binding").exists())
        self.assertEqual(self.call("show",p["id"])["state"],"prepared_not_sent")
        # Different subject and request identity cannot be replayed.
        other=self.prepare()
        self.call("inspect-sent",other["id"],body=raw,code=1)

    def test_binding_denied_late_corrupt_and_concurrent(self):
        d=self.draft()
        self.call("inspect-sent",d["id"],body=self.sent_copy(d),code=1)
        self.call("deny",d["id"])
        self.call("inspect-sent",d["id"],body=self.sent_copy(d),code=1)
        p=self.prepare();self.imported(p,self.reply(p))
        self.call("inspect-sent",p["id"],body=self.sent_copy(p),code=1)
        p=self.prepare(); raw=self.sent_copy(p); preview=self.call("inspect-sent",p["id"],body=raw)
        cmd=("bind-sent",p["id"],"--source-digest",preview["source_digest"],"--confirm")
        fixture=self.root/"sent.eml";fixture.write_bytes(raw);fixture.chmod(0o600)
        with fixture.open("rb") as a, fixture.open("rb") as b:
            children=[subprocess.Popen(self.command(*cmd),stdin=stream,stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE,cwd=self.root) for stream in (a,b)]
            outcomes=[]
            for child in children:
                out,err=child.communicate(timeout=9);self.assertEqual(child.returncode,0,err)
                outcomes.append(json.loads(out))
        self.assertEqual(*outcomes)
        path=self.path(p,"sent-binding"); obj=json.loads(path.read_bytes())
        obj["body_digest"]="0"*64;path.write_bytes(self.canonical(obj))
        self.call("show",p["id"],code=1)
        self.call("inspect-reply",p["id"],body=self.reply(outcomes[0]),code=1)

    def test_private_storage_and_tampered_import(self):
        target=self.root/"outside";target.write_bytes(b"untouched");target.chmod(0o600)
        for make in (lambda path:path.symlink_to(target),lambda path:os.link(target,path),lambda path:os.mkfifo(path,0o600)):
            p=self.prepare();make(self.path(p,"reply"))
            self.call("show",p["id"],code=1)
        p=self.prepare();r=self.imported(p,self.reply(p));path=self.path(p,"reply")
        obj=json.loads(path.read_bytes());obj["body"]="tampered";path.write_bytes(self.canonical(obj))
        self.call("show",p["id"],code=1)
        self.assertEqual(target.read_bytes(),b"untouched")
        alias=self.root/"alias";alias.symlink_to(self.box,target_is_directory=True)
        self.call("init",outbox=alias,code=1)
        self.box.chmod(0o755);self.call("init",code=1)


if __name__ == "__main__":
    unittest.main()
