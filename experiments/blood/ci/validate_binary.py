"""Trusted runtime-image validator. Never executes the compiler output."""
import hashlib
import os
from pathlib import Path
import stat
import struct
import sys

def validate(path, machine, uid):
    path=Path(path)
    if sorted(os.listdir(path.parent)) != [path.name]:
        raise ValueError("Unexpected compiler output inventory")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                info.st_uid == uid and 64 <= info.st_size <= 64*1024**2 and
                not info.st_mode & (stat.S_ISUID | stat.S_ISGID) and info.st_mode & 0o111):
            raise ValueError("Unsafe compiler output")
        with os.fdopen(fd, "rb", closefd=False) as inp:
            head = inp.read(64)
            if head[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", head, 18)[0] != machine:
                raise ValueError("Wrong native ELF architecture")
            inp.seek(0)
            result = hashlib.file_digest(inp, "sha256").hexdigest()
        after = os.fstat(fd)
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("Compiler output changed")
        return result
    finally:
        os.close(fd)

if __name__ == "__main__":
    machine = {"linux-x86_64": 62, "linux-arm64": 183}[sys.argv[1]]
    print(validate("/out/dot-cli", machine, 65534))
