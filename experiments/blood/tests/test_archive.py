"""Synthetic evidence for archive gate; no third-party archive execution."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

EXTRACTOR = Path(__file__).resolve().parents[1] / "ci" / "extract.py"


class ArchiveTest(unittest.TestCase):
    def probe(self, extra=(), valid=True, wrong_hash=False):
        with tempfile.TemporaryDirectory() as temp:
            here = Path(temp)
            archive, output = here / "fixture.tar.gz", here / "output"
            with tarfile.open(archive, "w:gz") as tar:
                for name in ("blood", "std-store/sysroot.k2"):
                    info = tarfile.TarInfo(name)
                    info.size = 1
                    tar.addfile(info, io.BytesIO(b"x"))
                for name, kind in extra:
                    info = tarfile.TarInfo(name)
                    info.type = kind
                    if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                        info.linkname = "blood"
                    tar.addfile(info)
            digest = "0"*64 if wrong_hash else hashlib.sha256(archive.read_bytes()).hexdigest()
            result = subprocess.run([sys.executable, "-I", str(EXTRACTOR), str(archive), str(output), digest],
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode == 0, valid)
            if valid:
                self.assertEqual((output / "blood").read_bytes(), b"x")
            else:
                self.assertFalse(output.exists())
    def test_valid(self):
        self.probe()
    def test_wrong_hash(self):
        self.probe(wrong_hash=True, valid=False)
    def test_symlink_hardlink_fifo(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with self.subTest(kind=kind):
                self.probe([("unsupported", kind)], valid=False)
    def test_traversal_absolute_and_duplicate(self):
        for name in ("../escape", "/absolute", "blood", "blood/nested", "std-store/../escape"):
            with self.subTest(name=name):
                self.probe([(name, tarfile.REGTYPE)], valid=False)


if __name__ == "__main__":
    unittest.main()
