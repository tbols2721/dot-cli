"""The pre-dispatch CLI parser must not echo untrusted arguments."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "dot-cli"
PROBE = "\x1b[31mfixture-argv\u009b\u202e"
DIAGNOSTIC = "Invalid command or arguments; use --help."


class ParserErrorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dot-cli-parser-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.outbox = str(self.root / "box")

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(CLI), *args], cwd=self.root,
            env={"PATH": "/usr/bin:/bin", "HOME": str(self.root),
                 "XDG_STATE_HOME": str(self.root), "LC_ALL": "C.UTF-8"},
            capture_output=True, timeout=5)

    def test_invalid_arguments_do_not_emit_raw_or_escaped_argv(self):
        cases = (
            ("--" + PROBE,),
            (PROBE,),
            ("mail", "capabilities", "--" + PROBE),
            ("mail", PROBE),
            ("mail", "--outbox", self.outbox, "init", "--" + PROBE),
            ("mail", "--outbox", self.outbox, "prepare", "synthetic-id",
             "--request-digest", "0"*64, "--" + PROBE),
            ("mail", "--outbox", self.outbox, "follow", "synthetic-id", "--seconds", PROBE),
            ("local", "--inbox", self.outbox, PROBE),
            ("local", "--inbox", self.outbox, "follow", "synthetic-id", "--seconds", PROBE),
            ("status", "--" + PROBE),
            ("mail", "draft", "--from", PROBE),  # missing --to
        )
        for machine in (False, True):
            for case in cases:
                with self.subTest(machine=machine, case=case):
                    run = self.invoke(*(["--json"] if machine else []), *case)
                    self.assertEqual(run.returncode, 2)
                    self.assertEqual(run.stdout, b"")
                    expected = (json.dumps({"error": DIAGNOSTIC, "kind": "usage"}) + "\n"
                                if machine else "dot-cli: " + DIAGNOSTIC + "\n")
                    self.assertEqual(run.stderr, expected.encode("ascii"))
                    self.assertLess(len(run.stderr), 128)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_help_and_nested_choices_are_still_available(self):
        for argv, expected in (
            (("--help",), b"mail"),
            (("mail", "--help"), b"import-reply"),
            (("mail", "prepare", "--help"), b"--request-digest"),
            (("local", "follow", "--help"), b"--seconds"),
            (("send", "--help"), b"--confirm"),
        ):
            run = self.invoke(*argv)
            self.assertEqual(run.returncode, 0)
            self.assertIn(expected, run.stdout)
            self.assertEqual(run.stderr, b"")
        for argv in ((), ("mail",), ("local",), ("mail", "prepare")):
            run = self.invoke(*argv)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stderr, ("dot-cli: " + DIAGNOSTIC + "\n").encode())
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
