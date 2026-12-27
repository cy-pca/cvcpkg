# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Dynamic-linkage metadata of ELF and Mach-O files, and the relocatability gate.

A bundle is unpacked into an arbitrary prefix, so every path the dynamic loader
follows must either be relative to the object (``$ORIGIN``, ``@rpath``,
``@loader_path``, ``@executable_path``) or belong to the operating system.  A
path into the machine that BUILT the bundle — the job's scratch prefix, a CI
runner's workspace, the build host's package manager — exists nowhere else, so
the program fails to start once installed:

    cmake: error while loading shared libraries: libcurl.so.4.8.0: cannot open
    shared object file   (RUNPATH /tmp/cvcpkg-builder/cvcpkg-job-cmake-.../lib)

    dyld: Library not loaded: /private/var/folders/.../cvcpkg-curl-.../install/
    lib/libcurl.4.dylib

Nothing used to check for this, and the relocation pass only ever looked at
``lib/`` — so the executables in ``bin/`` shipped with builder paths for several
revisions of cmake on every platform.  :func:`audit_tree` reads the linkage of
every ELF/Mach-O object in a staged bundle and reports each such path, and
:func:`builder_path_reason` is the shared definition of "a builder path" that
the relocation pass in :mod:`cvcpkg.builder` rewrites against.

Like :mod:`cvcpkg.glibc`, the files are parsed here in Python instead of shelling
out to readelf/objdump/otool: those are not installed on every builder (no otool
off macOS, no readelf on a stock macOS or BSD), and a gate that silently skips
itself where its tool is missing is worse than none.
"""

from __future__ import annotations

import os
import posixpath
import re
import struct
import tempfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from cvcpkg.haikuports import BASE_SYSTEM_LIBS
from cvcpkg.platform import platform_family

# ── ELF ─────────────────────────────────────────────────────────

_ELF_MAGIC = b"\x7fELF"
_ET_EXEC, _ET_DYN = 2, 3
_PT_LOAD, _PT_DYNAMIC, _PT_INTERP = 1, 2, 3
_DT_NULL, _DT_NEEDED, _DT_STRTAB, _DT_STRSZ = 0, 1, 5, 10
_DT_SONAME, _DT_RPATH, _DT_RUNPATH = 14, 15, 29

# ── Mach-O ──────────────────────────────────────────────────────

_MH_MAGIC, _MH_MAGIC_64 = 0xFEEDFACE, 0xFEEDFACF
_FAT_MAGIC, _FAT_MAGIC_64 = 0xCAFEBABE, 0xCAFEBABF
_MH_EXECUTE, _MH_DYLIB, _MH_BUNDLE = 0x2, 0x6, 0x8
_LC_REQ_DYLD = 0x80000000
_LC_LOAD_DYLIB = 0xC
_LC_ID_DYLIB = 0xD
_LC_LAZY_LOAD_DYLIB = 0x20
_LC_LOAD_WEAK_DYLIB = 0x18 | _LC_REQ_DYLD
_LC_RPATH = 0x1C | _LC_REQ_DYLD
_LC_REEXPORT_DYLIB = 0x1F | _LC_REQ_DYLD
_LC_LOAD_UPWARD_DYLIB = 0x23 | _LC_REQ_DYLD
_LOAD_COMMANDS = {
    _LC_LOAD_DYLIB,
    _LC_LOAD_WEAK_DYLIB,
    _LC_REEXPORT_DYLIB,
    _LC_LAZY_LOAD_DYLIB,
    _LC_LOAD_UPWARD_DYLIB,
}
# A fat header's arch count, read where a Java class file keeps its version
# (both start 0xCAFEBABE).  file(1) uses the same cut-off: a class file's major
# version is >= 45, no universal binary has that many slices.
_FAT_MAX_ARCHS = 20


@dataclass(frozen=True)
class Linkage:
    """What the dynamic loader reads from one object.

    ``needed`` is DT_NEEDED (ELF) or every LC_*_DYLIB load (Mach-O), ``rpaths``
    the DT_RUNPATH/DT_RPATH entries or LC_RPATHs, ``soname`` the DT_SONAME or
    LC_ID_DYLIB.  ``dt_rpath`` is set when an ELF search path is a legacy
    DT_RPATH with no DT_RUNPATH, so an editor can keep it one (patchelf
    ``--force-rpath``).  ``weak`` are the Mach-O loads (also in ``needed``)
    that are LC_LOAD_WEAK_DYLIB only: dyld starts the object without them.
    For a universal Mach-O the slices are merged; a load strong in any slice
    is strong.
    """

    format: str  # "elf" | "macho"
    kind: str  # "executable" | "shared" | "bundle"
    needed: tuple[str, ...] = ()
    rpaths: tuple[str, ...] = ()
    soname: str | None = None
    dt_rpath: bool = False
    weak: tuple[str, ...] = ()
    blank_rpath: bool = False


def read_linkage(path: Path | str) -> Linkage | None:
    """Linkage of the ELF or Mach-O object at *path*; None for anything else.

    Only objects the loader maps on their own are returned: ELF executables and
    shared objects, Mach-O executables, dylibs and bundles.  Relocatable
    objects, static archives, dSYM companions, scripts and data are None, as is
    a file too damaged to parse — callers walk whole install trees and must not
    trip over a stray ``.o`` or a truncated test fixture.
    """
    try:
        with open(path, "rb") as f:
            head = f.read(8)
            if head[:4] == _ELF_MAGIC:
                return _read_elf(f)
            if len(head) >= 8:
                return _read_macho_any(f, head)
    except (OSError, struct.error, ValueError, IndexError):
        return None
    return None


@dataclass
class _ElfDynamic:
    kind: str
    tags: list[tuple[int, int]]
    str_off: int | None = None  # file offset of the dynamic string table
    strings: bytes = b""
    dyn_off: int | None = None  # file offset of the dynamic section (entry i at + i*size)
    ent_fmt: str = ""  # struct format of one dynamic entry (tag, value)

    def string(self, at: int) -> str:
        stop = self.strings.find(b"\0", at)
        return self.strings[at : stop if stop >= 0 else len(self.strings)].decode(
            "utf-8", "replace"
        )


def _parse_elf(f: BinaryIO) -> _ElfDynamic | None:
    f.seek(0)
    ident = f.read(16)
    is64 = ident[4] == 2
    end = "<" if ident[5] == 1 else ">"
    if is64:
        hdr = f.read(48)
        e_type = struct.unpack_from(end + "H", hdr, 0)[0]
        e_phoff = struct.unpack_from(end + "Q", hdr, 16)[0]
        e_phentsize, e_phnum = struct.unpack_from(end + "HH", hdr, 38)
        ph_fmt = end + "IIQQQQQQ"  # type flags offset vaddr paddr filesz memsz align
    else:
        hdr = f.read(36)
        e_type = struct.unpack_from(end + "H", hdr, 0)[0]
        e_phoff = struct.unpack_from(end + "I", hdr, 12)[0]
        e_phentsize, e_phnum = struct.unpack_from(end + "HH", hdr, 26)
        ph_fmt = end + "IIIIIIII"  # type offset vaddr paddr filesz memsz flags align
    if e_type not in (_ET_EXEC, _ET_DYN) or not e_phoff or not e_phnum:
        return None

    f.seek(e_phoff)
    table = f.read(e_phentsize * e_phnum)
    loads: list[tuple[int, int, int]] = []  # (vaddr, offset, filesz)
    dynamic: tuple[int, int] | None = None  # (offset, filesz)
    has_interp = False
    for i in range(e_phnum):
        ph = struct.unpack_from(ph_fmt, table, i * e_phentsize)
        if is64:
            p_type, _flags, p_offset, p_vaddr, _paddr, p_filesz = ph[:6]
        else:
            p_type, p_offset, p_vaddr, _paddr, p_filesz = ph[:5]
        if p_type == _PT_LOAD:
            loads.append((p_vaddr, p_offset, p_filesz))
        elif p_type == _PT_DYNAMIC:
            dynamic = (p_offset, p_filesz)
        elif p_type == _PT_INTERP:
            has_interp = True
    # ET_DYN is a shared object or a PIE executable; only the latter asks for
    # an interpreter.
    kind = "executable" if e_type == _ET_EXEC or has_interp else "shared"
    if dynamic is None:
        return _ElfDynamic(kind, [])  # static executable

    f.seek(dynamic[0])
    blob = f.read(dynamic[1])
    ent_fmt = end + ("qQ" if is64 else "iI")
    ent_size = struct.calcsize(ent_fmt)
    tags: list[tuple[int, int]] = []
    for off in range(0, len(blob) - ent_size + 1, ent_size):
        tag, val = struct.unpack_from(ent_fmt, blob, off)
        if tag == _DT_NULL:
            break
        tags.append((tag, val))
    dyn = _ElfDynamic(kind, tags, dyn_off=dynamic[0], ent_fmt=ent_fmt)
    strtab = next((v for t, v in tags if t == _DT_STRTAB), None)
    strsz = next((v for t, v in tags if t == _DT_STRSZ), None)
    if strtab is None or not strsz:
        return dyn
    # DT_STRTAB is an address; map it to a file offset through the PT_LOAD
    # segment that contains it.
    dyn.str_off = next(
        (off + strtab - va for va, off, sz in loads if va <= strtab < va + sz),
        None,
    )
    if dyn.str_off is not None:
        f.seek(dyn.str_off)
        dyn.strings = f.read(strsz)
    return dyn


def _read_elf(f: BinaryIO) -> Linkage | None:
    dyn = _parse_elf(f)
    if dyn is None:
        return None
    if not dyn.strings:
        return Linkage("elf", dyn.kind)
    tags = dyn.tags
    needed = tuple(dyn.string(v) for t, v in tags if t == _DT_NEEDED)
    # The loader searches DT_RUNPATH and ignores DT_RPATH when both are
    # present; report both — either one shipping a builder path is a defect.
    rpaths: list[str] = []
    blank = False
    for t, v in tags:
        if t in (_DT_RUNPATH, _DT_RPATH):
            raw = dyn.string(v)
            rpaths.extend(e for e in raw.split(":") if e)
            # A wholly empty string is an emptied search path (see
            # rewrite_elf_rpath); an empty entry among others is the cwd.
            blank = blank or (bool(raw) and "" in raw.split(":"))
    soname = next((dyn.string(v) for t, v in tags if t == _DT_SONAME), None)
    present = {t for t, _ in tags}
    dt_rpath = _DT_RPATH in present and _DT_RUNPATH not in present
    return Linkage("elf", dyn.kind, needed, tuple(rpaths), soname, dt_rpath, blank_rpath=blank)


def rewrite_elf_rpath(path: Path | str, value: str) -> bool:
    """Set every DT_RUNPATH/DT_RPATH of the ELF at *path* to *value*, in place.

    Only ever overwrites the existing string in ``.dynstr`` (NUL-padded), so it
    returns False without touching the file when *value* is longer than the
    string it replaces, or when there is no RPATH to rewrite.  An empty *value*
    leaves an empty search path.  In-place is the edit that is always safe: it
    adds no segment (NetBSD's ld.elf_so refuses objects with a third PT_LOAD,
    which is what growing ``.dynstr`` with patchelf produces) and needs no tool,
    so the relocation pass works on a builder without patchelf.
    """
    with open(path, "r+b") as f:
        if f.read(4) != _ELF_MAGIC:
            return False
        dyn = _parse_elf(f)
        if dyn is None or dyn.str_off is None:
            return False
        slots = sorted({v for t, v in dyn.tags if t in (_DT_RUNPATH, _DT_RPATH)})
        if not slots:
            return False
        encoded = value.encode()
        for at in slots:
            if len(encoded) > len(dyn.string(at).encode()):
                return False
        for at in slots:
            old_len = len(dyn.string(at).encode())
            f.seek(dyn.str_off + at)
            f.write(encoded + b"\0" * (old_len - len(encoded) + 1))
    return True


def relativize_elf_needed(path: Path | str, under: Sequence[str] = ("/",)) -> list[str]:
    """Point each absolute DT_NEEDED of the ELF at *path* at its basename, in place.

    A library without a DT_SONAME (OpenBSD's convention: its libxcb.so.2.0
    carries none) is recorded in a consumer's DT_NEEDED as the path it was
    linked by, and meson links dependencies by absolute path, so xkbcommon-x11
    on OpenBSD NEEDED ``<job>/cvcpkg-prefix-.../lib/libxcb.so.2.0``.  Only
    entries whose path starts with one of *under* are changed.

    The basename is the tail of that very string in ``.dynstr``, so only the
    entry's value moves to it: nothing is written to ``.dynstr``, nothing grows
    (NetBSD refuses a grown object), and a tail-merged string that shares those
    bytes is left intact.  The loader then finds the library by name through
    the object's RPATH, as for any other dependency.  Returns the old values of
    the entries it rewrote.
    """
    changed: list[str] = []
    with open(path, "r+b") as f:
        if f.read(4) != _ELF_MAGIC:
            return changed
        dyn = _parse_elf(f)
        if dyn is None or dyn.str_off is None or dyn.dyn_off is None:
            return changed
        size = struct.calcsize(dyn.ent_fmt)
        for i, (tag, val) in enumerate(dyn.tags):
            if tag != _DT_NEEDED:
                continue
            name = dyn.string(val)
            if not name.startswith("/") or not any(name.startswith(u) for u in under):
                continue
            base = name.rsplit("/", 1)[1]
            if not base:
                continue
            f.seek(dyn.dyn_off + i * size)
            f.write(struct.pack(dyn.ent_fmt, tag, val + len(name.encode()) - len(base.encode())))
            changed.append(name)
    return changed


def _read_macho_any(f: BinaryIO, head: bytes) -> Linkage | None:
    magic_be = struct.unpack(">I", head[:4])[0]
    if magic_be in (_FAT_MAGIC, _FAT_MAGIC_64):
        nfat = struct.unpack(">I", head[4:8])[0]
        if not 0 < nfat < _FAT_MAX_ARCHS:
            return None  # a Java class file
        is64 = magic_be == _FAT_MAGIC_64
        entry = 32 if is64 else 20
        f.seek(8)
        table = f.read(entry * nfat)
        slices = []
        for i in range(nfat):
            if is64:
                offset = struct.unpack_from(">Q", table, i * entry + 8)[0]
            else:
                offset = struct.unpack_from(">I", table, i * entry + 8)[0]
            sl = _read_macho(f, offset)
            if sl is not None:
                slices.append(sl)
        if not slices:
            return None
        strong = {e for s in slices for e in s.needed if e not in s.weak}
        return Linkage(
            "macho",
            slices[0].kind,
            _dedupe(e for s in slices for e in s.needed),
            _dedupe(e for s in slices for e in s.rpaths),
            next((s.soname for s in slices if s.soname), None),
            weak=_dedupe(e for s in slices for e in s.weak if e not in strong),
        )
    return _read_macho(f, 0)


def _read_macho(f: BinaryIO, base: int) -> Linkage | None:
    f.seek(base)
    raw = f.read(4)
    if len(raw) < 4:
        return None
    if struct.unpack("<I", raw)[0] in (_MH_MAGIC, _MH_MAGIC_64):
        end = "<"
    elif struct.unpack(">I", raw)[0] in (_MH_MAGIC, _MH_MAGIC_64):
        end = ">"
    else:
        return None
    is64 = struct.unpack(end + "I", raw)[0] == _MH_MAGIC_64
    hdr = f.read(24)
    _cpu, _sub, filetype, ncmds, sizeofcmds, _flags = struct.unpack(end + "6I", hdr)
    kind = {_MH_EXECUTE: "executable", _MH_DYLIB: "shared", _MH_BUNDLE: "bundle"}.get(filetype)
    if kind is None:
        return None
    f.seek(base + (32 if is64 else 28))
    cmds = f.read(sizeofcmds)
    needed: list[str] = []
    weak: list[str] = []
    strong: set[str] = set()
    rpaths: list[str] = []
    soname: str | None = None
    off = 0
    for _ in range(ncmds):
        if off + 8 > len(cmds):
            break
        cmd, cmdsize = struct.unpack_from(end + "II", cmds, off)
        if cmdsize < 8:
            break
        if cmd in _LOAD_COMMANDS or cmd in (_LC_ID_DYLIB, _LC_RPATH):
            name_off = struct.unpack_from(end + "I", cmds, off + 8)[0]
            body = cmds[off + name_off : off + cmdsize]
            stop = body.find(b"\0")
            name = body[: stop if stop >= 0 else len(body)].decode("utf-8", "replace")
            if cmd == _LC_RPATH:
                rpaths.append(name)
            elif cmd == _LC_ID_DYLIB:
                soname = name
            else:
                needed.append(name)
                if cmd == _LC_LOAD_WEAK_DYLIB:
                    weak.append(name)
                else:
                    strong.add(name)
        off += cmdsize
    return Linkage(
        "macho",
        kind,
        tuple(needed),
        tuple(rpaths),
        soname,
        weak=tuple(n for n in dict.fromkeys(weak) if n not in strong),
    )


def _dedupe(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def iter_objects(root: Path) -> Iterator[tuple[Path, Linkage]]:
    """Every ELF/Mach-O object under *root* (symlinks not followed), sorted.

    The top-level ``src/`` of a prefix or bundle is skipped: it holds source
    packages' staged upstream trees (docs/source-recipes.md), which are data to
    build from -- a prebuilt test fixture in one is not a shipped program, and
    rewriting or auditing it would alter the source a consumer builds.
    """
    for dirpath, dirs, names in os.walk(root):
        if Path(dirpath) == Path(root) and "src" in dirs:
            dirs.remove("src")
        dirs.sort()
        for name in sorted(names):
            p = Path(dirpath) / name
            if p.is_symlink() or not p.is_file():
                continue
            link = read_linkage(p)
            if link is not None:
                yield p, link


# ── What counts as a builder path ───────────────────────────────

# Scratch directories cvcpkg itself creates: the builder's work root, its
# per-job / per-prefix dirs and every tempfile.mkdtemp(prefix="cvcpkg-<x>-")
# (8-character random suffix).  Matched as one path component.
_CVCPKG_TEMP_COMPONENT = re.compile(r"^cvcpkg-(builder|.+-[a-z0-9_]{8})$")

# Roots that only ever hold throwaway build state — the OS temp dirs and the
# workspaces of CI runners (GitHub-hosted macOS/Linux, container jobs).  A
# library loaded from one of these on an end user's machine is at best missing
# and at worst planted (/tmp is world-writable).
_EPHEMERAL_ROOTS = (
    "/tmp/",
    "/var/tmp/",
    "/private/tmp/",
    "/var/folders/",
    "/private/var/folders/",
    "/home/runner/work/",
    "/Users/runner/work/",
    "/__w/",
    "/github/workspace/",
)

# Mach-O references are allowed to be absolute only into the OS itself.  A
# clean Mac has nothing else at a fixed path — not Homebrew (/opt/homebrew,
# /usr/local), not MacPorts (/opt/local) — so anything outside these is a
# dependency the bundle does not carry and did not declare.
MACOS_SYSTEM_ROOTS = ("/usr/lib/", "/System/")


def _norm(p: str) -> str:
    return p.rstrip("/") + "/"


def _ephemeral_roots() -> tuple[str, ...]:
    """Fixed ephemeral roots plus the ones this host is configured with."""
    extra = [tempfile.gettempdir()]
    for var in ("TMPDIR", "RUNNER_TEMP", "RUNNER_WORKSPACE", "GITHUB_WORKSPACE"):
        if os.environ.get(var):
            extra.append(os.environ[var])
    out = list(_EPHEMERAL_ROOTS)
    for e in extra:
        if e and os.path.isabs(e) and len(e.strip("/")) > 0:
            out.append(_norm(e))
            real = os.path.realpath(e)
            if real != e:
                out.append(_norm(real))
    return tuple(dict.fromkeys(out))


def _expand_prefixes(prefixes: Sequence[Path | str]) -> tuple[str, ...]:
    """*prefixes* as normalised strings, plus their realpaths.

    macOS hands out /var/folders/... while the linker records the resolved
    /private/var/folders/..., so both spellings must match.
    """
    out: list[str] = []
    for p in prefixes:
        if not p:
            continue
        s = str(p)
        out.append(_norm(s))
        out.append(_norm(os.path.realpath(s)))
    return tuple(dict.fromkeys(out))


def relative_to_prefixes(value: str, prefixes: Sequence[Path | str]) -> str | None:
    """The part of *value* below the longest of *prefixes* containing it, or None.

    ``"/tmp/job/prefix/lib"`` against ``["/tmp/job/prefix"]`` is ``"lib"``; a
    value equal to a prefix is ``"."``.
    """
    probe = _norm(value)
    best: str | None = None
    for p in _expand_prefixes(prefixes):
        if probe.startswith(p) and (best is None or len(p) > len(best)):
            best = p
    if best is None:
        return None
    return probe[len(best) :].strip("/") or "."


def is_relative_entry(value: str) -> bool:
    """True for loader-relative entries: ``$ORIGIN``, ``@rpath``, ``@loader_path`` …"""
    return value.startswith(("$ORIGIN", "${ORIGIN}", "@"))


# An ELF search-path entry the loader expands against the object: ``$ORIGIN``
# (or ``${ORIGIN}``) on its own or as the first path component.
_ORIGIN_ENTRY = re.compile(r"^\$(\{ORIGIN\}|ORIGIN)(/|$)")


def elf_rpath_entry_problem(value: str) -> str | None:
    """Why an ELF RUNPATH/RPATH entry can never work as shipped, or None.

    The loader resolves an entry that is neither absolute nor ``$ORIGIN``-
    relative against the process's current directory, so in a package it is
    never right.  Nearly always it is a ``$ORIGIN`` that something expanded on
    the way to the linker: ``-Wl,-rpath,$ORIGIN`` in an autotools recipe's
    ``LDFLAGS`` reaches the Makefile as ``$ORIGIN``, where make reads ``$O`` as
    an empty variable and links ``RIGIN`` (libxshmfence, libXext, openssh); a
    shell that expands ``$ORIGIN`` leaves ``$ORIGIN/../lib`` as ``/../lib``.
    Absolute entries are not judged here (see :func:`builder_path_reason`).
    """
    if _ORIGIN_ENTRY.match(value):
        return None
    if value.startswith("/"):
        if value == "/.." or value.startswith("/../"):
            return (
                "the $ORIGIN of a loader-relative entry was expanded to nothing on its "
                "way to the linker; the loader would search the host's directories"
            )
        return None
    head = value.split("/", 1)[0]
    if head in ("$", "$$") or (len(head) >= 3 and "$ORIGIN".endswith(head)):
        return "a mangled $ORIGIN (make or the shell expanded part of it before the linker saw it)"
    return (
        "a relative path, which the loader searches from the process's current "
        "directory rather than from the object; use $ORIGIN/... or an absolute path"
    )


def builder_path_reason(
    value: str, temp_prefixes: Sequence[Path | str] = (), *, _roots: tuple[str, ...] | None = None
) -> str | None:
    """Why *value* is a path into the build machine, or None if it is not one.

    *temp_prefixes* are this build's own scratch prefixes (deps, build-tool and
    install dirs); the rest is recognised by shape: cvcpkg's temp-dir names,
    OS temp dirs and CI runner workspaces.
    """
    if not value.startswith("/"):
        return None
    probe = _norm(value)
    for p in _expand_prefixes(temp_prefixes):
        if probe.startswith(p):
            return "this build's scratch prefix"
    if any(_CVCPKG_TEMP_COMPONENT.match(c) for c in value.split("/")):
        return "a cvcpkg build directory"
    for root in _roots if _roots is not None else _ephemeral_roots():
        if probe.startswith(root):
            return "a temporary or CI-workspace directory"
    return None


# ── Which shipped libraries an object can reach ─────────────────

# Platforms whose shipped libraries must be reachable through each object's own
# RUNPATH.  Linux only for now: its builders have patchelf, which the relocation
# pass needs to ADD a missing entry.  NetBSD refuses objects patchelf has grown
# (see recipes/curl), the FreeBSD builders lack patchelf, OpenBSD bakes absolute
# run paths at install time, so on those a missing entry cannot be fixed at pack
# time yet and checking for it would only fail the pack.
REACH_PLATFORMS = frozenset({"linux"})

# Platforms whose bundles have no loader paths to check.
NO_LOADER_PATHS = frozenset({"windows", "wasm", "wasm-mt", "wasi", "cosmo", "any"})


def _is_library(rel_dir: str, name: str) -> bool:
    """Whether a file *name* in *rel_dir* can be a shared library: an ELF
    ``.so``, a ``.dylib``, or a framework's binary (``Foo.framework/Foo``)."""
    return ".so" in name or name.endswith(".dylib") or (".framework" in rel_dir and "." not in name)


def library_index(
    roots: Sequence[Path | str], extra: Mapping[str, Iterable[str]] | None = None
) -> dict[str, set[str]]:
    """Directory of every shared-library file under *roots*, by file name.

    Directories are relative to the root they were found in, POSIX-style
    (``lib``, ``lib/engines-3``).  A bundle and its runtime dependencies are
    unpacked into one prefix, so the same relative directory names the same
    place once installed -- which is what lets the bundle and its deps prefix
    be indexed together.  Symlinks count: a NEEDED name is usually one.
    *extra* merges in libraries indexed some other way (:func:`index_files`).
    """
    index: dict[str, set[str]] = {name: set(dirs) for name, dirs in (extra or {}).items()}
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for dirpath, _dirs, names in os.walk(root):
            rel = Path(os.path.relpath(dirpath, root)).as_posix()
            for name in names:
                if _is_library(rel, name):
                    index.setdefault(name, set()).add(rel)
    return index


def index_files(paths: Iterable[str]) -> dict[str, set[str]]:
    """:func:`library_index` of prefix-relative POSIX file paths -- an installed
    bundle's ``contents.files`` -- rather than of a directory walk."""
    index: dict[str, set[str]] = {}
    for p in paths:
        rel, _, name = p.rpartition("/")
        if _is_library(rel, name):
            index.setdefault(name, set()).add(rel or ".")
    return index


def origin_dirs(rel_dir: str, rpaths: Iterable[str]) -> set[str]:
    """The directories (relative to the prefix) that *rpaths*' ``$ORIGIN``
    entries name for an object in *rel_dir*.  Entries escaping the prefix and
    absolute ones are left out: neither reaches a shipped library."""
    out: set[str] = set()
    for e in rpaths:
        for tok in ("$ORIGIN", "${ORIGIN}"):
            if e == tok or e.startswith(tok + "/"):
                d = posixpath.normpath(posixpath.join(rel_dir, e[len(tok) :].lstrip("/") or "."))
                if d != ".." and not d.startswith("../"):
                    out.add(d)
    return out


def unreachable_libs(
    rel_dir: str, link: Linkage, index: dict[str, set[str]]
) -> list[tuple[str, list[str]]]:
    """``(name, homes)`` for each NEEDED library *index* says the prefix ships
    that no RUNPATH entry of *link* (an object in *rel_dir*) reaches.

    The loader then finds it only through ``LD_LIBRARY_PATH`` -- or takes a
    different copy from the host's own directories: +cvc.6 openssl's
    bin/openssl had no RUNPATH, NEEDED libssl.so.3, and loaded the distro's.
    """
    reached = origin_dirs(rel_dir, link.rpaths)
    out: list[tuple[str, list[str]]] = []
    for name in link.needed:
        homes = index.get(name) if "/" not in name else None
        if homes and not homes & reached:
            out.append((name, _by_preference(homes)))
    return out


def _by_preference(homes: Iterable[str]) -> list[str]:
    return sorted(homes, key=lambda h: (h != "lib", len(h), h))


# ── Libraries nothing declares ──────────────────────────────────

# ELF sonames, by stem (the name up to ".so"), that every system of their kind
# has, Haiku's base package among them.  A package in the build prefix can ship
# one too -- the gfortran toolchain keeps lib64/libgcc_s.so.1 -- and a bundle
# linking it still needs nothing declared.
_ELF_SYSTEM_STEMS = BASE_SYSTEM_LIBS | frozenset(
    # The C library and what glibc splits out of it; FreeBSD's libthr and libkvm.
    "libc libm libpthread libdl librt libutil libresolv libcrypt libnsl libanl libmvec "
    "libthread_db libthr libexecinfo libkvm "
    # Compiler runtimes.
    "libgcc_s libstdc++ libsupc++ libc++ libc++abi libcxxrt "
    # The GL and Vulkan entry points, which the GPU driver installs.
    "libGL libEGL libGLX libOpenGL libGLESv1_CM libGLESv2 libGLdispatch libvulkan".split()
)
# ld-linux-x86-64.so.2, ld-musl-aarch64.so.1, ld64.so.2; glibc's NSS modules.
_ELF_SYSTEM_STEM_PREFIXES = ("ld-", "ld64", "libnss_", "libc.musl-")

# The OS's own library directories, per platform -- never where ports,
# pkgsrc or an administrator install (/usr/local, /usr/pkg).  On linux the
# multiarch subdirectories (lib/x86_64-linux-gnu) are read too.
_SYSTEM_LIB_DIRS = {
    "linux": ("/lib", "/lib64", "/usr/lib", "/usr/lib64"),
    "freebsd": ("/lib", "/usr/lib"),
    "openbsd": ("/usr/lib", "/usr/X11R6/lib"),
    "netbsd": ("/lib", "/usr/lib", "/usr/X11R7/lib"),
    "haiku": ("/boot/system/lib",),
}


def is_system_soname(name: str) -> bool:
    """Whether the bare ELF soname *name* is one every system of its kind has
    (``libc.so.6``, ``libgcc_s.so.1``, ``ld-linux-x86-64.so.2``, ``libroot.so``)."""
    stem = name.split(".so", 1)[0]
    return stem in _ELF_SYSTEM_STEMS or stem.startswith(_ELF_SYSTEM_STEM_PREFIXES)


def system_libraries(platform: str, sysroot: Path | str = "/") -> frozenset[str]:
    """Shared-library names in *platform*'s own library directories under *sysroot*.

    Only meaningful on a host running *platform*: the builder calls it when it
    packs natively, so a library the OS provides -- FreeBSD's base
    ``liblzma.so.5``, NetBSD's ``libz.so.1`` -- is not reported as undeclared
    just because a cvcpkg package in the build prefix ships the same name.
    """
    names: set[str] = set()
    for d in _SYSTEM_LIB_DIRS.get(platform_family(platform), ()):
        top = Path(sysroot) / d.lstrip("/")
        dirs = [top]
        if platform == "linux" and top.is_dir():
            dirs += sorted(p for p in top.iterdir() if "-linux-" in p.name and p.is_dir())
        for sub in dirs:
            try:
                names.update(e.name for e in os.scandir(sub) if _is_library("", e.name))
            except OSError:
                continue
    return frozenset(names)


# Where each BSD's third-party packages install (ports, pkgsrc), as opposed to
# the base system.  The BSD environments put these on every build's -I/-L, so
# configure finds a package the builder happens to have; a consumer without
# that package cannot load what links it.
HOST_PACKAGE_ROOTS = {"freebsd": "/usr/local", "openbsd": "/usr/local", "netbsd": "/usr/pkg"}


def host_package_libraries(
    platform: str, sysroot: Path | str = "/", extra_dirs: Iterable[str] = ()
) -> dict[str, set[str]]:
    """Shared-library names in *platform*'s package tree under *sysroot*, with
    the absolute directories that hold them.

    Read are ``<root>/lib`` (:data:`HOST_PACKAGE_ROOTS`) and those of
    *extra_dirs* inside the root -- an object's absolute RUNPATH, such as
    ``/usr/local/lib/perl5/5.42/mach/CORE`` for libperl.  Like
    :func:`system_libraries`, only meaningful on a host running *platform*.
    """
    root = HOST_PACKAGE_ROOTS.get(platform_family(platform))
    if root is None:
        return {}
    dirs = [f"{root}/lib", *(d for d in extra_dirs if d.startswith(f"{root}/"))]
    out: dict[str, set[str]] = {}
    for d in dict.fromkeys(posixpath.normpath(d) for d in dirs):
        try:
            with os.scandir(Path(sysroot) / d.lstrip("/")) as entries:
                for e in entries:
                    if _is_library("", e.name):
                        out.setdefault(e.name, set()).add(d)
        except OSError:
            continue
    return out


_OPENBSD_SONAME = re.compile(r"^(.+\.so)(?:\.(\d+)(?:\.(\d+))?)?$")


class _Sonames:
    """Library names looked up as *platform*'s loader matches a NEEDED name.

    Exact everywhere but OpenBSD, whose ld.so satisfies ``libfoo.so.X.Y`` with
    the highest ``libfoo.so.X.Z``, Z >= Y, and an unversioned ``libfoo.so``
    (ffmpeg's NEEDED ``libavcodec.so``) with the highest version of any.
    """

    def __init__(self, index: Mapping[str, Iterable[str]] | Iterable[str], platform: str):
        self.index: Mapping[str, Iterable[str]] = (
            index if isinstance(index, Mapping) else {n: () for n in index}
        )
        self.by_stem: dict[str, list[tuple[int, int, str]]] | None = None
        if platform == "openbsd":
            self.by_stem = {}
            for name in self.index:
                m = _OPENBSD_SONAME.match(name)
                if m and m.group(2) is not None:
                    version = (int(m.group(2)), int(m.group(3) or 0), name)
                    self.by_stem.setdefault(m.group(1), []).append(version)

    def match(self, name: str) -> str | None:
        if name in self.index:
            return name
        m = _OPENBSD_SONAME.match(name) if self.by_stem is not None else None
        if m is None:
            return None
        found = self.by_stem.get(m.group(1), []) if self.by_stem is not None else []
        if m.group(2) is not None:
            major, minor = int(m.group(2)), int(m.group(3) or 0)
            found = [v for v in found if v[0] == major and v[1] >= minor]
        return max(found)[2] if found else None

    def get(self, name: str) -> Iterable[str] | None:
        found = self.match(name)
        return None if found is None else self.index[found]


def _sonames(index: Mapping[str, Iterable[str]] | Iterable[str] | None, platform: str) -> _Sonames:
    return index if isinstance(index, _Sonames) else _Sonames(index or {}, platform)


def _ships(index: Mapping[str, Iterable[str]] | _Sonames, ref: str) -> bool:
    """Whether *index* holds the file *ref* names: ``libz.1.dylib``, or a tail
    with directories (``QtCore.framework/Versions/A/QtCore``)."""
    d, _, name = ref.rpartition("/")
    homes = index.get(name) or ()
    return any(not d or h == d or h.endswith("/" + d) for h in homes)


def undeclared_libs(
    link: Linkage,
    shipped: Mapping[str, Iterable[str]],
    prefix_libs: Mapping[str, Iterable[str]] | None = None,
    system_libs: Iterable[str] = (),
    host_libs: Mapping[str, Iterable[str]] | None = None,
    platform: str = "",
) -> list[tuple[str, str, list[str]]]:
    """``(value, source, homes)`` for each library *link* loads by name that
    neither *shipped* (the bundle and its runtime closure, indexed like
    :func:`library_index`) nor the OS provides.  *source* says who has it
    instead: ``"prefix"`` -- *prefix_libs*, the build's deps prefix, in the
    *homes* directories -- ``"host"`` -- *host_libs*, the build host's package
    tree (:func:`host_package_libraries`) -- or ``""``, nothing known.

    Mach-O: every ``@rpath/`` load.  The OS's own dylibs are loaded by absolute
    path (``/usr/lib``, ``/System``), so an ``@rpath`` library the bundle does
    not carry is missing on a clean Mac -- unless the object also searches an
    OS directory (``LC_RPATH /usr/lib/swift``), where it may be found.  A weak
    load (:attr:`Linkage.weak`) is optional by design, so it is reported only
    when *prefix_libs* has it: then the build linked the prefix's copy.

    ELF: a bare NEEDED name only when *prefix_libs* or *host_libs* has it.
    ``libc.so.6`` is a bare name too, and an absent library may be the host's
    to provide; the leaks this catches are a library that is in the build
    prefix only because the prefix is shared (pack-all's populate prefix), and
    one a BSD build found in the host's ports or pkgsrc (OpenBSD ffmpeg's
    ``libiconv.so.7.1``), never declared.  Names of :func:`is_system_soname`
    and those in *system_libs* (see :func:`system_libraries`) are never
    reported.  Names are matched as *platform*'s loader matches them
    (:class:`_Sonames`).
    """
    out: list[tuple[str, str, list[str]]] = []
    prefix = _sonames(prefix_libs, platform)
    if link.format == "macho":
        if any(r.startswith(MACOS_SYSTEM_ROOTS) for r in link.rpaths):
            return out
        for n in link.needed:
            tail = n[len("@rpath/") :] if n.startswith("@rpath/") else ""
            if not tail or _ships(shipped, tail):
                continue
            homes = _by_preference(prefix.get(tail.rpartition("/")[2]) or ())
            if homes or n not in link.weak:
                out.append((n, "prefix" if homes else "", homes))
        return out
    ships, system, host = (
        _sonames(shipped, platform),
        _sonames(system_libs, platform),
        _sonames(host_libs, platform),
    )
    for n in link.needed:
        if "/" in n or is_system_soname(n) or ships.match(n) or system.match(n):
            continue
        for source, index in (("prefix", prefix), ("host", host)):
            homes = index.get(n)
            if homes:
                out.append((n, source, _by_preference(homes)))
                break
    return out


# ── The gate ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Finding:
    path: str  # object, relative to the audited root
    field: str  # RUNPATH, NEEDED, LC_RPATH, LC_LOAD_DYLIB, ...
    value: str
    reason: str
    # A search-path entry that is malformed (see elf_rpath_entry_problem) rather
    # than pointing into the build machine; the pack error explains how to fix it.
    malformed: bool = False

    def __str__(self) -> str:
        return f"{self.path}: {self.field} {self.value} ({self.reason})"


@dataclass
class AuditResult:
    objects: int = 0
    findings: list[Finding] = field(default_factory=list)
    # Library names the undeclared-library check reported (see undeclared_libs):
    # from the build prefix or nowhere, and from the build host's packages.
    undeclared: set[str] = field(default_factory=set)
    host_packages: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.findings


def _macos_reason(value: str, builder: str | None) -> str | None:
    if builder or not value.startswith("/"):
        return builder
    if value.startswith(MACOS_SYSTEM_ROOTS):
        return None
    if value.startswith(("/opt/homebrew/", "/usr/local/")):
        return "the build host's Homebrew"
    if value.startswith("/opt/local/"):
        return "the build host's MacPorts"
    return "outside the OS; a clean Mac does not have it"


def audit_tree(
    root: Path,
    platform: str,
    temp_prefixes: Sequence[Path | str] = (),
    allow: Sequence[str] = (),
    dep_libs: Mapping[str, Iterable[str]] | None = None,
    prefix_libs: Mapping[str, Iterable[str]] | None = None,
    unlisted_libs: Mapping[str, Iterable[str]] | None = None,
    system_libs: Iterable[str] = (),
    host_libs: Mapping[str, Iterable[str]] | None = None,
) -> AuditResult:
    """Every loader path under *root* that will not exist once it is installed.

    ELF (linux, the BSDs, haiku): RUNPATH/RPATH entries, and NEEDED/SONAME
    values that carry a directory, must not point into the build machine (see
    :func:`builder_path_reason`).  Absolute system dirs (``/usr/local/lib`` on
    FreeBSD, ``/usr/pkg/lib`` on NetBSD) stay legal there.  Each RUNPATH/RPATH
    entry must also be well formed: absolute or ``$ORIGIN``-relative, never a
    bare relative path such as the ``RIGIN`` a make-expanded ``$ORIGIN`` leaves,
    and never empty beside other entries (see :func:`elf_rpath_entry_problem`).
    No ``allow`` entry excuses either.

    Mach-O (macos): LC_RPATH, LC_*_DYLIB and LC_ID_DYLIB must be loader-relative
    or inside the OS (``/usr/lib``, ``/System``) — a builder path, Homebrew or
    MacPorts is reported.

    Linux (``REACH_PLATFORMS``): every NEEDED library that the bundle, or one
    of its runtime dependencies (*dep_libs*, indexed like
    :func:`library_index`), ships must be reachable through the object's own
    ``$ORIGIN`` RUNPATH -- otherwise the loader takes the host's copy (see
    :func:`unreachable_libs`).

    Every platform, when *dep_libs* is given: a library an object loads by name
    -- a Mach-O ``@rpath/`` load, an ELF bare NEEDED that *prefix_libs* (the
    build's deps prefix, indexed like :func:`library_index`) has -- must be
    shipped by the bundle or a runtime dependency, or belong to the OS (see
    :func:`undeclared_libs`; *system_libs* are names the OS is known to
    provide).  Otherwise it was linked from a package in the build prefix that
    nothing declares, and a clean install lacks it.  ``None`` means the runtime
    closure is not known, so this is not checked.  *unlisted_libs* count as
    shipped here too: the deps-prefix libraries no installed manifest lists,
    which may belong to a runtime dependency whose manifest lists no files.
    On the BSDs, *host_libs* (:func:`host_package_libraries`) are what the
    build host's ports or pkgsrc hold: an ELF bare NEEDED found only there is
    reported as well, since a consumer without that package cannot load it.

    *allow* lists prefixes a recipe vouches for (``package.linkage_allow``):
    absolute ones for paths -- e.g. a vendor framework installed at a fixed
    location -- and ``@rpath/...`` or bare-name ones for libraries the bundle
    loads from outside its closure.  It never excuses a builder path.  Windows
    and wasm bundles have nothing to check and return an empty result.
    """
    result = AuditResult()
    if platform in NO_LOADER_PATHS:
        return result
    roots = _ephemeral_roots()
    allowed = tuple(a for a in allow if a)
    reach = platform in REACH_PLATFORMS
    # What the bundle and its runtime closure ship, beside each other once installed.
    index = library_index([root], dep_libs) if reach or dep_libs is not None else None
    declared: _Sonames | None = None
    if index is not None and dep_libs is not None:
        merged = {name: set(dirs) for name, dirs in index.items()}
        for name, dirs in (unlisted_libs or {}).items():
            merged.setdefault(name, set()).update(dirs)
        declared = _Sonames(merged, platform)
    prefix, system, host = (
        _sonames(prefix_libs, platform),
        _sonames(system_libs, platform),
        _sonames(host_libs, platform),
    )

    def check(rel: str, fld: str, value: str, macho: bool) -> None:
        if not value or is_relative_entry(value):
            return
        builder = builder_path_reason(value, temp_prefixes, _roots=roots)
        reason = _macos_reason(value, builder) if macho else builder
        # The allowlist vouches for fixed install locations; nothing can vouch
        # for a builder path.
        if reason and not (builder is None and allowed and value.startswith(allowed)):
            result.findings.append(Finding(rel, fld, value, reason))

    for obj, link in iter_objects(root):
        result.objects += 1
        rel = obj.relative_to(root).as_posix()
        macho = link.format == "macho"
        rp_field = "LC_RPATH" if macho else ("RPATH" if link.dt_rpath else "RUNPATH")
        for e in link.rpaths:
            problem = None if macho else elf_rpath_entry_problem(e)
            if problem:
                result.findings.append(Finding(rel, rp_field, e, problem, malformed=True))
            else:
                check(rel, rp_field, e, macho)
        if link.blank_rpath:
            result.findings.append(
                Finding(
                    rel,
                    rp_field,
                    "",
                    "an empty entry among others: the loader searches the current directory "
                    "(an unset variable in the link line, or a stray ':')",
                    malformed=True,
                )
            )
        for n in link.needed:
            if macho or "/" in n:
                check(rel, "LC_LOAD_DYLIB" if macho else "NEEDED", n, macho)
        if link.soname and (macho or "/" in link.soname):
            check(rel, "LC_ID_DYLIB" if macho else "SONAME", link.soname, macho)
        if reach and index is not None and not macho:
            rel_dir = posixpath.dirname(rel) or "."
            for name, homes in unreachable_libs(rel_dir, link, index):
                result.findings.append(
                    Finding(
                        rel,
                        "NEEDED",
                        name,
                        f"shipped in {homes[0]}/ but no RUNPATH entry reaches it, so the "
                        "loader would take the host's copy",
                    )
                )
        if declared is not None:
            found = undeclared_libs(link, declared, prefix, system, host, platform)
            for value, source, homes in found:
                if allowed and value.startswith(allowed):
                    continue
                where = ""
                if source:
                    who = (
                        "the build prefix has"
                        if source == "prefix"
                        else "the build host's packages have"
                    )
                    where = f"only {who} it, in {homes[0]}/; "
                fld = "NEEDED" if not macho else "LC_LOAD_DYLIB"
                if value in link.weak:
                    fld = "LC_LOAD_WEAK_DYLIB"
                result.findings.append(
                    Finding(
                        rel,
                        fld,
                        value,
                        f"{where}neither this bundle nor a runtime dependency ships it",
                    )
                )
                names = result.host_packages if source == "host" else result.undeclared
                names.add(value.rpartition("/")[2])
    return result


def format_findings(findings: Sequence[Finding], limit: int = 40) -> str:
    lines = [f"  {f}" for f in findings[:limit]]
    if len(findings) > limit:
        lines.append(f"  ... and {len(findings) - limit} more")
    return "\n".join(lines)
