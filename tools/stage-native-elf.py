#!/usr/bin/env python3
"""Copy a fresh Cargo build output to a single-link test executable.

This is for a private disposable build directory, not general file import.
Cargo's top-level release binary can have another hard link under deps.
Never execute an unchecked symlink or a nonregular input.
"""
import hashlib
import os
from pathlib import Path
import stat
import sys

LIMIT = 64 * 1024**2


def metadata(s):
    return s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def stage(source, dest):
    sfd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        before = os.fstat(sfd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or not before.st_mode & stat.S_IXUSR or before.st_mode & 0o022
                or not 64 <= before.st_size <= LIMIT):
            raise ValueError("Expected bounded regular Cargo output")
        # Exclusive new file in trusted disposable parent. No overwrite.
        dfd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o700)
        try:
            count = 0
            digest = hashlib.sha256()
            while True:
                block = os.read(sfd, min(65536, before.st_size + 1 - count))
                if not block:
                    break
                count += len(block)
                if count > before.st_size:
                    raise ValueError("Cargo output grew during staging")
                digest.update(block)
                pending = memoryview(block)
                while pending:
                    n = os.write(dfd, pending)
                    if n <= 0:
                        raise ValueError("Staged executable write failed")
                    pending = pending[n:]
            if (count != before.st_size or metadata(os.fstat(sfd)) != metadata(before)
                    or metadata(os.stat(source, follow_symlinks=False)) != metadata(before)):
                raise ValueError("Cargo output changed during staging")
            os.fsync(dfd)
            after = os.fstat(dfd)
            if (not stat.S_ISREG(after.st_mode) or after.st_nlink != 1
                    or stat.S_IMODE(after.st_mode) != 0o700 or after.st_uid != os.getuid()
                    or metadata(os.stat(dest, follow_symlinks=False)) != metadata(after)
                    or after.st_size != count
                    or (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)):
                raise ValueError("Expected independent single-link staged executable")
        finally:
            os.close(dfd)
        return digest.hexdigest()
    finally:
        os.close(sfd)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Expected Cargo output and new staging file")
    try:
        digest = stage(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError):
        raise SystemExit("Cargo executable staging failed") from None
    print("Staged Cargo executable SHA256:", digest)


if __name__ == "__main__":
    main()
