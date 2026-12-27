# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""FreeBSD columns: the pack-time check that keeps one major's bundles out of another's.

FreeBSD keeps one binary ABI per major release (``platform.FREEBSD_COLUMNS``):
a program built on 14.x links base's ``libutil.so.9``, which 15.x replaced with
``libutil.so.10``, so it does not start there::

    ld-elf.so.1: Shared object "libutil.so.9" not found, required by "python3.13"

and one built on 15.x does not start on 14.x at all.  So ``freebsd`` (14.x) and
``freebsd15`` are separate catalog keys, and a bundle must hold objects built
on its column's major.  On a fleet whose FreeBSD builders run different
releases that is decided by which builder picked the job -- glibc.py's
lottery -- so it is checked here, where the artifact is in hand.

The evidence is the ELF note every FreeBSD-built object carries: an
``NT_FREEBSD_ABI_TAG`` (name ``FreeBSD``, type 1) whose 32-bit value is the
``__FreeBSD_version`` it was linked against, 1404000 for 14.4 and 1501000 for
15.1.  Its major is the value // 100000.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

from cvcpkg.platform import FREEBSD_LEGACY_MAJOR, freebsd_column_major

NT_FREEBSD_ABI_TAG = 1
_PT_NOTE = 4
_SHT_NOTE = 7
_NOTE_NAME = b"FreeBSD\0"


def _notes(data: bytes, off: int, size: int, endian: str):
    """(name, type, desc) of each note in data[off:off+size]."""
    end = min(off + size, len(data))
    while off + 12 <= end:
        namesz, descsz, ntype = struct.unpack_from(endian + "III", data, off)
        off += 12
        name = data[off : off + namesz]
        off += (namesz + 3) & ~3
        desc = data[off : off + descsz]
        off += (descsz + 3) & ~3
        if off > end:
            return
        yield name, ntype, desc


def abi_version(data: bytes) -> int | None:
    """The ``__FreeBSD_version`` an ELF object's ABI tag records, or None.

    Reads the PT_NOTE segments of an executable or shared object, and the
    SHT_NOTE sections of anything without program headers.  None for an object
    with no FreeBSD tag (not FreeBSD-built, or not ELF).
    """
    if len(data) < 52 or data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] not in (1, 2):
        return None
    endian = "<" if data[5] == 1 else ">"
    try:
        if data[4] == 2:  # ELFCLASS64
            phoff, shoff = struct.unpack_from(endian + "QQ", data, 0x20)
            phentsize, phnum, shentsize, shnum = struct.unpack_from(endian + "HHHH", data, 0x36)
            segments = [
                struct.unpack_from(endian + "IIQQQQ", data, phoff + i * phentsize)
                for i in range(phnum)
            ]
            spans = [(s[2], s[5]) for s in segments if s[0] == _PT_NOTE]
            if not spans:
                sections = [
                    struct.unpack_from(endian + "IIQQQQ", data, shoff + i * shentsize)
                    for i in range(shnum)
                ]
                spans = [(s[4], s[5]) for s in sections if s[1] == _SHT_NOTE]
        else:  # ELFCLASS32
            phoff, shoff = struct.unpack_from(endian + "II", data, 0x1C)
            phentsize, phnum, shentsize, shnum = struct.unpack_from(endian + "HHHH", data, 0x2A)
            segments = [
                struct.unpack_from(endian + "IIIIII", data, phoff + i * phentsize)
                for i in range(phnum)
            ]
            spans = [(s[1], s[4]) for s in segments if s[0] == _PT_NOTE]
            if not spans:
                sections = [
                    struct.unpack_from(endian + "IIIIII", data, shoff + i * shentsize)
                    for i in range(shnum)
                ]
                spans = [(s[4], s[5]) for s in sections if s[1] == _SHT_NOTE]
        for off, size in spans:
            for name, ntype, desc in _notes(data, off, size, endian):
                if name == _NOTE_NAME and ntype == NT_FREEBSD_ABI_TAG and len(desc) >= 4:
                    return struct.unpack_from(endian + "I", desc)[0]
    except struct.error:
        return None
    return None


def built_majors(root: Path) -> dict[int, list[str]]:
    """FreeBSD major -> the files under *root* (relative paths) built on it.

    Symlinks are skipped (their targets are visited), and so is anything with
    no FreeBSD ABI tag.
    """
    out: dict[int, list[str]] = {}
    root = Path(root)
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = Path(dirpath, name)
            if path.is_symlink() or not path.is_file():
                continue
            try:
                with open(path, "rb") as f:
                    if f.read(4) != b"\x7fELF":
                        continue
                    data = b"\x7fELF" + f.read()
            except OSError:
                continue
            version = abi_version(data)
            if version is not None:
                out.setdefault(version // 100000, []).append(path.relative_to(root).as_posix())
    return out


def check_column(root: Path, platform: str) -> tuple[bool, str]:
    """Do the objects under *root* belong in the *platform* column?

    ``freebsd15`` needs every tagged object built on 15.x; ``freebsd`` (the
    legacy column) on 14.x or older.  Returns ``(ok, message)``; a tree with
    no FreeBSD-tagged object (scripts, data) passes.
    """
    want = freebsd_column_major(platform)
    if want is None:
        return True, f"{platform} is not a FreeBSD column"
    majors = built_majors(root)
    if not majors:
        return True, "no FreeBSD-built ELF objects"
    if want == FREEBSD_LEGACY_MAJOR:
        bad = {m: f for m, f in majors.items() if m > want}
        need = f"{want}.x or older"
    else:
        bad = {m: f for m, f in majors.items() if m != want}
        need = f"{want}.x"
    found = ", ".join(f"{m}.x: {len(f)}" for m, f in sorted(majors.items()))
    if bad:
        examples = "; ".join(
            f"{', '.join(files[:3])}{' ...' if len(files) > 3 else ''} built on {m}.x"
            for m, files in sorted(bad.items())
        )
        return False, (
            f"the {platform} column needs objects built on FreeBSD {need} ({found}): {examples}. "
            f"Build it on a FreeBSD {need} builder."
        )
    return True, f"{platform}: every object built on FreeBSD {need} ({found})"
