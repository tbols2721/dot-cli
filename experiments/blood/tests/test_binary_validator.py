"""Synthetic ELF headers only; never an actual executable."""
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ci"))
from validate_binary import validate

def header(machine=62):
    data=bytearray(64)
    data[:6]=b"\x7fELF\x02\x01"
    struct.pack_into("<H",data,18,machine)
    return bytes(data)

class BinaryValidatorTest(unittest.TestCase):
    def test_valid_and_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"dot-cli";path.write_bytes(header());path.chmod(0o700)
            self.assertEqual(validate(path,62,os.getuid()),hashlib.sha256(header()).hexdigest())
            with self.assertRaises(ValueError):validate(path,183,os.getuid())
    def test_inventory_and_nonexecutability(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"dot-cli";path.write_bytes(header())
            with self.assertRaises(ValueError):validate(path,62,os.getuid())
            path.chmod(0o700);(Path(tmp)/"extra").touch()
            with self.assertRaises(ValueError):validate(path,62,os.getuid())
    def test_symlink_hardlink_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);out=root/"out";out.mkdir()
            original=root/"original";original.write_bytes(header());original.chmod(0o700)
            path=out/"dot-cli";path.symlink_to(original)
            with self.assertRaises(OSError):validate(path,62,os.getuid())
            path.unlink();os.link(original,path)
            with self.assertRaises(ValueError):validate(path,62,os.getuid())
            path.unlink();os.mkfifo(path,0o700)
            with self.assertRaises(ValueError):validate(path,62,os.getuid())
if __name__=="__main__":unittest.main()
