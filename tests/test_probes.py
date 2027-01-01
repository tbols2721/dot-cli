import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlparse, parse_qs
from tools.protocol_probe import inventory, SCHEMAS
from tools.desktop_probe import make_draft, launch_capabilities


def fixture(root, special=None, method="thread/start"):
    for i, name in enumerate(SCHEMAS):
        choice = method if i == 0 else f"test/{i}"
        variant = {"properties": {"method": {"enum": [choice]}}}
        (root / f"{name}.json").write_text(json.dumps({"oneOf": [variant]}))
    if special:
        special(root)


class InventoryTests(unittest.TestCase):
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            fixture(p)
            result = inventory(p)
            self.assertEqual(result["counts"], dict.fromkeys(SCHEMAS, 1))
            self.assertTrue(result["known_codex_capabilities"]["new_thread"])
            self.assertFalse(result["live_session_connected"])
            self.assertEqual(result["dot_name_matches"], [])

    def test_lexical_match_not_capability(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            fixture(p, method="dot/send")
            result = inventory(p)
            self.assertEqual(result["dot_name_matches"], ["dot/send"])
            self.assertEqual(result["personal_dot_messaging"], "not established by this schema inventory")

    def test_missing_symlink_and_bad_enum(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            fixture(p)
            (p / "ServerRequest.json").unlink()
            with self.assertRaises(ValueError):
                inventory(p)
            (p / "ServerRequest.json").symlink_to("ClientRequest.json")
            with self.assertRaises(ValueError):
                inventory(p)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            fixture(p, method="bad\x1bmethod")
            with self.assertRaises(ValueError):
                inventory(p)

    def test_duplicate_rule_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            fixture(p)
            q = p / "ClientRequest.json"
            doc = json.loads(q.read_text())
            doc["oneOf"] *= 2
            q.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                inventory(p)


class DesktopTest(unittest.TestCase):
    def test_encodes_all_query_values(self):
        prompt = "Review & report? #literal = yes\n$HOME"
        url = urlparse(make_draft(prompt))
        self.assertEqual((url.scheme, url.netloc), ("codex", "new"))
        self.assertEqual(parse_qs(url.query), {"prompt": [prompt]})
        self.assertEqual(url.fragment, "")

    def test_unsafe_inputs(self):
        for value in (" ", "x" * 4097, "test\x1b[2J", "test\x00"):
            with self.subTest(value=repr(value[:10])):
                with self.assertRaises(ValueError):
                    make_draft(value)
        with self.assertRaises(ValueError):
            make_draft("draft", "relative")
        # percent-encoded multi-byte data can exceed URI limit
        with self.assertRaises(ValueError):
            make_draft("é" * 2048)

    def test_workspace(self):
        with tempfile.TemporaryDirectory(prefix="space & ") as d:
            self.assertEqual(parse_qs(urlparse(make_draft("draft", d)).query)["path"], [d])

    def test_probe_never_claims_sent(self):
        result = launch_capabilities()
        self.assertFalse(result["application_opened"])
        self.assertEqual(result["actual_dot_send_receive"], "not established")


if __name__ == "__main__":
    unittest.main()
