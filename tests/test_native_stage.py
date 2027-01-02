"""Synthetic regression for private fresh Cargo-product staging."""
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("stage_native_elf", Path(__file__).resolve().parents[1] / "tools/stage-native-elf.py")
stage_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage_module)


class StageNativeTests(unittest.TestCase):
    def test_hardlink_fresh_copy_exact(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            original = directory / "release"
            original.write_bytes(b"synthetic executable fixture" * 100)
            original.chmod(0o700)
            os.link(original, directory / "deps")
            self.assertEqual(original.stat().st_nlink, 2)
            dest = directory / "stage"
            digest = stage_module.stage(original, dest)
            self.assertEqual(digest, hashlib.sha256(original.read_bytes()).hexdigest())
            self.assertEqual(original.read_bytes(), dest.read_bytes())
            self.assertEqual(dest.stat().st_nlink, 1)
            self.assertNotEqual(dest.stat().st_ino, original.stat().st_ino)
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o700)
            with self.assertRaises(FileExistsError):
                stage_module.stage(original, dest)
            self.assertEqual(dest.read_bytes(), original.read_bytes())

    def test_refuse_nonregular_symlink_bounds_and_destination(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            original = directory / "release"
            original.write_bytes(b"x" * 64)
            original.chmod(0o700)
            link = directory / "symlink"
            link.symlink_to(original)
            fifo = directory / "fifo"
            os.mkfifo(fifo, 0o600)
            short = directory / "short"
            short.write_bytes(b"x" * 63)
            short.chmod(0o700)
            large = directory / "large"
            with large.open("wb") as fd:
                fd.truncate(stage_module.LIMIT + 1)
            large.chmod(0o700)
            nonexec = directory / "nonexec"
            nonexec.write_bytes(b"x" * 64)
            nonexec.chmod(0o600)
            dest = directory / "stage"
            for source in (link, fifo, directory, short, large, nonexec):
                with self.subTest(source=source.name):
                    with self.assertRaises((OSError, ValueError)):
                        stage_module.stage(source, dest)
                    self.assertFalse(dest.exists())
            dest.symlink_to(original)
            with self.assertRaises(FileExistsError):
                stage_module.stage(original, dest)
            self.assertEqual(original.read_bytes(), b"x" * 64)
