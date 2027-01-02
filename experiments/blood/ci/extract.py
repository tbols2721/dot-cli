"""Extract only regular files/directories from the exact pinned archive."""
from pathlib import Path, PurePosixPath
import hashlib
import shutil
import sys
import tarfile

def require(ok):
    if not ok:
        raise ValueError("Unsafe or unexpected archive")

archive, output, expected = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
require(archive.is_file() and not archive.is_symlink() and 0 < archive.stat().st_size <= 512 * 1024**2)
with archive.open("rb") as stream:
    require(hashlib.file_digest(stream, "sha256").hexdigest() == expected)
require(not output.exists() and not output.is_symlink())
with tarfile.open(archive, "r:gz") as tar:
    files, directories = {}, set()
    total = 0
    for count, member in enumerate(tar, 1):
        require(count <= 200000)
        name = member.name.rstrip("/")
        if name.startswith("./"):
            name = name[2:]
        if member.isdir() and not name:
            continue
        path = PurePosixPath(name)
        require(name and not path.is_absolute() and str(path) == name)
        require(all(part not in ("", ".", "..") for part in path.parts))
        require(all(c.isascii() and (c.isalnum() or c in "/._-+") for c in name))
        require(name not in files and name not in directories)
        require(not member.issparse() and (member.type in (tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE)))
        if member.isdir():
            require(member.size == 0)
            directories.add(name)
        else:
            require(0 <= member.size <= 512 * 1024**2)
            total += member.size
            require(total <= 2 * 1024**3)
            files[name] = member
    require("blood" in files and "std-store/sysroot.k2" in files)
    require(all(str(p) not in files for name in files.keys() | directories for p in PurePosixPath(name).parents))
    output.mkdir(mode=0o700)
    for name in sorted(directories):
        (output / name).mkdir(parents=True, exist_ok=True)
    for name, member in files.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with tar.extractfile(member) as inp, target.open("xb") as out:
            shutil.copyfileobj(inp, out, 65536)
        require(target.stat().st_size == member.size)
        target.chmod(0o700 if member.mode & 0o111 else 0o600)
