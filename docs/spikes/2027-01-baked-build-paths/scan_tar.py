"""Scan a tar stream on stdin for builder paths baked into packaged files.

Usage: zstd -dc bundle.tar.zst | python3 -I scan_tar.py NAME VERSION >> hits.jsonl

One JSON line per (member, distinct string): the printable run around each
match, the member's kind (elf/pyc/script/text/binary) and, for ELF, the
section the match sits in.
"""

import json
import re
import struct
import sys
import tarfile

PAT = re.compile(
    rb"/cvcpkg-(?:builder|[A-Za-z0-9_+.-]+-[a-z0-9_]{8})/"
    rb"|/home/runner/work/|/__w/|/github/workspace/"
)
PRINTABLE = set(range(0x20, 0x7F)) | {0x09}
MAX_IN_MEMORY = 1536 * 1024 * 1024
CHUNK = 64 * 1024 * 1024


def printable_run(data, start, end):
    lo = start
    while lo > 0 and data[lo - 1] in PRINTABLE and start - lo < 400:
        lo -= 1
    hi = end
    while hi < len(data) and data[hi] in PRINTABLE and hi - end < 400:
        hi += 1
    return data[lo:hi].decode("latin-1")


def elf_sections(data):
    """[(name, offset, size)] for an in-memory ELF, or [] when unparsable."""
    try:
        if data[:4] != b"\x7fELF":
            return []
        is64 = data[4] == 2
        end = "<" if data[5] == 1 else ">"
        if is64:
            shoff, = struct.unpack_from(end + "Q", data, 0x28)
            shentsize, shnum, shstrndx = struct.unpack_from(end + "HHH", data, 0x3A)
        else:
            shoff, = struct.unpack_from(end + "I", data, 0x20)
            shentsize, shnum, shstrndx = struct.unpack_from(end + "HHH", data, 0x2E)
        secs = []
        for i in range(shnum):
            base = shoff + i * shentsize
            if is64:
                name, typ, _fl, _addr, off, size = struct.unpack_from(end + "IIQQQQ", data, base)
            else:
                name, typ, _fl, _addr, off, size = struct.unpack_from(end + "IIIIII", data, base)
            secs.append([name, typ, off, size])
        stroff = secs[shstrndx][2]
        out = []
        for name, typ, off, size in secs:
            z = data.index(b"\x00", stroff + name)
            nm = data[stroff + name : z].decode("latin-1")
            if typ == 8:  # NOBITS
                size = 0
            out.append((nm, off, size))
        return out
    except Exception:
        return []


def section_at(secs, pos):
    for nm, off, size in secs:
        if off <= pos < off + size:
            return nm
    return "?"


def kind_of(name, head):
    if head[:4] == b"\x7fELF":
        return "elf"
    if name.endswith(".pyc"):
        return "pyc"
    if head[:2] == b"#!":
        return "script"
    if b"\x00" not in head[:8192]:
        return "text"
    return "binary"


def scan_member(pkg, ver, name, fobj, size, out):
    seen = set()
    if size <= MAX_IN_MEMORY:
        data = fobj.read()
        kind = kind_of(name, data[:8192])
        secs = elf_sections(data) if kind == "elf" else []
        for m in PAT.finditer(data):
            s = printable_run(data, m.start(), m.end())
            sec = section_at(secs, m.start()) if kind == "elf" else ""
            key = (s, sec)
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > 60:
                break
            out.write(json.dumps({"pkg": pkg, "ver": ver, "file": name, "kind": kind,
                                  "section": sec, "s": s}) + "\n")
        return
    # Huge member: chunked scan, no section mapping.
    head = fobj.read(8192)
    kind = kind_of(name, head)
    carry = head
    while True:
        buf = fobj.read(CHUNK)
        data = carry + buf
        for m in PAT.finditer(data):
            s = printable_run(data, m.start(), m.end())
            if s in seen:
                continue
            seen.add(s)
            if len(seen) > 60:
                break
            out.write(json.dumps({"pkg": pkg, "ver": ver, "file": name, "kind": kind,
                                  "section": "(huge)", "s": s}) + "\n")
        if not buf:
            break
        carry = data[-1024:]


def main():
    pkg, ver = sys.argv[1], sys.argv[2]
    out = sys.stdout
    n = 0
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|*") as tf:
        for ti in tf:
            if not ti.isreg():
                continue
            n += 1
            f = tf.extractfile(ti)
            if f is None:
                continue
            scan_member(pkg, ver, ti.name, f, ti.size, out)
    sys.stderr.write(f"{pkg} {ver}: {n} files\n")


if __name__ == "__main__":
    main()
