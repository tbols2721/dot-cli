#!/usr/bin/env python3
"""Native C selected-reply stage. Only explicit synthetic files/local state."""
import argparse
import concurrent.futures
import fcntl
import os
from pathlib import Path
import random
import resource
import signal
import subprocess
import time
import unittest

import mail_protocol as m
from mail_selected_reply import SelectedReplyContract, alternative


class CReplyContract(SelectedReplyContract):
    def test_exact_capabilities_and_selected_consent(self):
        c = self.call(m.CAND, "capabilities")
        for k in ("prepare_rfc5322", "selected_reply_import", "selected_sent_binding"):
            self.assertIs(c[k], True)
        for k in ("mail_client_invocation", "email_transport", "mailbox_access", "automatic_send", "direct_dot_api"):
            self.assertIs(c[k], False)
        p = self.prepared(m.CAND); rid = p["id"]; raw = m.selected(p)
        before = self.inventory()
        for args in (
            ("import-reply", rid, "--confirm"),
            ("import-reply", rid, "--source-digest", m.digest(raw)),
            ("import-reply", rid, "--source-digest", m.digest(raw), "--confirm", "--confirm"),
            ("import-reply", rid, "--source-digest", m.digest(raw), "--source-digest", m.digest(raw), "--confirm"),
            ("inspect-reply", rid, "--confirm"),
            ("inspect-reply", rid, "--source-digest", m.digest(raw)),
            ("import-reply", rid, "--source-digest", "0" * 64, "--confirm"),
            ("send", rid), ("mailbox", rid), ("login", rid),
        ):
            self.call(m.CAND, *args, body=raw, code=1)
        self.assertEqual(self.inventory(), before)
        self.exchange(p, raw)

    def test_boundary_extent_and_opaque_html(self):
        p = self.prepared(m.CAND); rid = p["id"]
        raw = alternative(p)
        # Maximum safe boundary, no newline after closing delimiter, LF only,
        # quoted/ASCII token variants, and reversed parts.
        for good in (
            raw.replace(b"alt-1", b"x" * 70),
            raw.rstrip(b"\r\n"),
            raw.replace(b"\r\n", b"\n"),
            raw.replace(b'"alt-1"', b'alt-1'),
            raw.replace(b"alt-1", b"a'b"),
            raw.replace(b"\r\n\r\n--alt-1", b"\r\n\r\n \t\r\n--alt-1", 1) + b" \t\r\n",
            alternative(p, reverse=True, html=b"<opaque>not interpreted</opaque>"),
        ):
            self.inspect_pair(p, good, m.REPLY)
        before = self.inventory()
        cases = (
            raw.replace(b"alt-1", b"x" * 71),
            raw.replace(b'boundary="alt-1"', b'boundary=""'),
            raw.replace(b'boundary="alt-1"', b'boundary="alt-1"; charset=utf-8'),
            raw.replace(b'boundary="alt-1"', b'boundary="alt-1"; boundary="alt-1"'),
            raw.replace(b'boundary="alt-1"', b'boundary="alt-1"\r\nContent-Transfer-Encoding: 8bit'),
            raw.replace(b'boundary="alt-1"', b'boundary="alt-1"\r\nContent-Disposition: inline'),
            raw + b"--alt-1--\r\n",
            raw + b"\x00",
            raw + b"another message",
            raw.replace(b"\r\n--alt-1--", b"\r\n--alt-1--junk"),
            raw.replace(b"--alt-1\r\nContent-Type", b"--alt-1\r\n\r\nContent-Type", 1),
            raw.replace(b"--alt-1\r\nContent-Type", b"--alt-1\r\n--alt-1\r\nContent-Type", 1),
            raw.replace(b"text/html; charset=utf-8", b"text/html; charset=utf-8\r\nContent-Type: text/html"),
            raw.replace(b"text/html; charset=utf-8", b"text/html; charset=utf-8\r\nContent-ID: <attachment>"),
            raw.replace(b"text/html; charset=utf-8", b"text/html; charset=utf-8\r\nContent-Transfer-Encoding: binary"),
            raw.replace(b"text/html; charset=utf-8", b"text/html; charset=invalid"),
            alternative(p, html=b"bad\x00"),
            alternative(p, html=b"bad\x7f"),
        )
        # Unquoted apostrophes are ambiguous to normative Python's RFC
        # parameter parser. Quoted spelling above is valid; exact same
        # delimiters with unquoted values must be refused by C.
        cases += tuple(raw.replace(b"alt-1", value).replace(b'"'+value+b'"', value)
                       for value in (b"a'b", b"'a", b"a'", b"a''b", b"a'b'c", b"utf-8''abc"))
        for bad in cases:
            self.call(m.CAND, "inspect-reply", rid, body=bad, code=1)
            self.call(m.CAND, "import-reply", rid, "--source-digest", m.digest(bad), "--confirm", body=bad, code=1)
            self.assertEqual(self.inventory(), before)
        # HTML bytes opaque, even with an intentionally invalid base64
        # payload; selected plain part only, no HTML decoding claim.
        opaque = alternative(p, html=b"not-valid-base64???").replace(
            b"text/html; charset=utf-8", b"text/html; charset=utf-8\r\nContent-Transfer-Encoding: base64")
        result = self.exchange(p, opaque)
        self.assertNotIn("not-valid-base64", str(result))
        self.assertNotIn(b"not-valid-base64", self.path(rid, "reply").read_bytes())

    def test_finite_raw_differential(self):
        p = self.prepared(); rid = p["id"]; before = self.inventory()
        plain = m.selected(p)
        multi = alternative(p)
        cases = [plain, multi, alternative(p, reverse=True), plain.replace(b"\r\n", b"\n")]
        quoted = multi.replace(b"alt-1", b"a'b")
        cases += [quoted, quoted.replace(b"\"a'b\"", b"a'b")]
        rng = random.Random(74382)
        alphabet = b"ABCxyz012 :;=<>@\r\n\x00\x7f\xff"
        for base in (plain, multi):
            for i in range(96):
                at = rng.randrange(len(base)); token = bytes([alphabet[rng.randrange(len(alphabet))]])
                if i % 3 == 0: changed = base[:at] + token + base[at+1:]
                elif i % 3 == 1: changed = base[:at] + token + base[at:]
                else: changed = base[:at] + base[at+1:]
                cases.append(changed)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.root), "XDG_STATE_HOME": str(self.root),
               "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        accepted = refused = stricter = 0
        for raw in cases:
            observations = []
            for impl in (m.REF, m.CAND):
                cmd = [str(impl), "--json", "mail", "--outbox", str(self.box), "inspect-reply", rid]
                result = subprocess.run(cmd, input=raw, capture_output=True, cwd=self.root, env=env, timeout=10)
                self.assertIn(result.returncode, (0, 1))
                stream = result.stdout if result.returncode == 0 else result.stderr
                self.assertTrue(stream.isascii() and all(32 <= b <= 126 for b in stream.rstrip(b"\n")))
                value = m.decode(stream)
                if result.returncode == 0:
                    self.assertEqual(result.stderr, b"")
                    self.assertIs(value["authenticated_reply"], False)
                    observations.append(value)
                else:
                    self.assertEqual(result.stdout, b"")
                    observations.append(None)
            expected, got = observations
            if got is not None:
                self.assertIsNotNone(expected, "Unexplained native-only acceptance")
                self.assertEqual(got, expected); accepted += 1
            elif expected is None: refused += 1
            else: stricter += 1
            self.assertEqual(self.inventory(), before)
        self.assertGreaterEqual(accepted, 4)
        self.assertGreater(refused, 0)
        self.assertEqual(accepted + refused + stricter, len(cases))
        print(f"Finite synthetic reply cases: {len(cases)}, exact accepts {accepted}, shared refusals {refused}, stricter C refusals {stricter}, native-only accepts 0")

    def test_native_import_lock_partial_publish_and_conflict(self):
        p = self.prepare(self.draft(m.CAND), m.CAND)
        p = self.bind(p, m.selected(p, sent=True), m.CAND, m.CAND)
        rid = p["id"]; raw = alternative(p)
        preview = self.inspect_pair(p, raw, m.REPLY)
        args = ("import-reply", rid, "--source-digest", preview["source_digest"], "--confirm")
        before = self.inventory()
        lock = os.open(self.box, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            start = time.monotonic()
            self.call(m.CAND, *args, body=raw, code=1)
            self.assertGreaterEqual(time.monotonic()-start, 1.8)
            self.assertLess(time.monotonic()-start, 7)
            self.assertEqual(self.inventory(), before)
        finally:
            os.close(lock)
        def limit():
            resource.setrlimit(resource.RLIMIT_FSIZE, (32,32))
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        cmd = [str(m.CAND), "--json", "mail", "--outbox", str(self.box), *args]
        env = {"PATH": "/usr/bin:/bin", "HOME": str(self.root), "XDG_STATE_HOME": str(self.root),
               "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run(cmd, input=raw, capture_output=True, cwd=self.root, env=env, timeout=10, preexec_fn=limit)
        self.assertEqual(r.returncode, 1); self.assertEqual(r.stdout, b"")
        self.assertEqual(self.inventory(), before)
        # Two competing exact confirmed imports. Only one immutable record
        # may win, both clients read same winner, no leftover staging file.
        other = m.selected(p, text="Different selected answer")
        def write(impl, payload):
            argv = [str(impl), "--json", "mail", "--outbox", str(self.box), "import-reply", rid,
                    "--source-digest", m.digest(payload), "--confirm"]
            return subprocess.run(argv, input=payload, capture_output=True, cwd=self.root, env=env, timeout=10)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(write, m.CAND, raw), pool.submit(write, m.REF, other)]
            results = [f.result(timeout=15) for f in futures]
        self.assertEqual(sorted(r.returncode for r in results), [0,1])
        winner = raw if results[0].returncode == 0 else other
        result = self.call(m.CAND, "show", rid)
        self.assertEqual(result, self.call(m.REF, "show", rid))
        self.assertEqual(result["source_digest"], m.digest(winner))
        self.assertEqual(result, self.call(m.CAND, "follow", rid, "--seconds", "0"))
        inventory = self.inventory()
        self.assertEqual(set(inventory)-set(before), {self.path(rid, "reply").name})
        self.assertEqual(result, self.call(m.CAND, "import-reply", rid, "--source-digest", m.digest(winner), "--confirm", body=winner))
        self.assertEqual(self.inventory(), inventory)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reference", type=Path, required=True)
    ap.add_argument("--candidate", type=Path, required=True)
    a = ap.parse_args()
    m.REF, m.CAND = (p.resolve(strict=True) for p in (a.reference, a.candidate))
    if m.REF == m.CAND:
        ap.error("Use distinct native C and reference.")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CReplyContract))
    raise SystemExit(not result.wasSuccessful())
