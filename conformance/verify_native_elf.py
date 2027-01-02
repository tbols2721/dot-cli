#!/usr/bin/env python3
"""Check a just-built native prototype ELF for the expected hardening policy."""
import argparse
from pathlib import Path
import platform
import re
import stat
import struct
import subprocess

def require(value, message):
    if not value:
        raise SystemExit(message)

def readelf(path, *args):
    return subprocess.run(["readelf",*args,str(path)],check=True,capture_output=True,
                          text=True,timeout=10,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("binary",type=Path)
    args=parser.parse_args()
    path=args.binary.absolute()
    info=path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and 64<=info.st_size<=64*1024**2,
            "Expected bounded regular binary")
    with path.open("rb") as stream:head=stream.read(64)
    arch={"x86_64":62,"aarch64":183}.get(platform.machine())
    require(arch is not None and head[:6]==b"\x7fELF\x02\x01" and
            struct.unpack_from("<HH",head,16)==(3,arch),"Expected native ELF64 ET_DYN")
    segments=readelf(path,"-W","-l").splitlines()
    stacks=[line.split() for line in segments if line.strip().startswith("GNU_STACK ")]
    require(len(stacks)==1 and stacks[0][-2]=="RW","Expected nonexecutable read/write stack")
    require(any(line.strip().startswith("GNU_RELRO ") for line in segments),"Missing GNU_RELRO")
    dynamic=readelf(path,"-W","-d")
    require("(FLAGS)" in dynamic and "BIND_NOW" in dynamic and
            re.search(r"\(FLAGS_1\).*\bNOW PIE\b",dynamic),"Missing immediate binding/PIE")
    require("(RPATH)" not in dynamic and "(RUNPATH)" not in dynamic,"Unexpected runtime search path")
    for lib in ("libjansson.so.4","libcrypto.so.3","libc.so.6"):
        require(f"Shared library: [{lib}]" in dynamic,"Missing expected dependency: "+lib)
    require("__stack_chk_fail" in readelf(path,"-W","--dyn-syms"),"Missing stack protection import")
    print("Native ELF hardening passed:",platform.machine(),path.name)
if __name__=="__main__":main()
