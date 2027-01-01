# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""Build-machine paths compiled into a bundle's files, and the pack gate for them.

:mod:`cvcpkg.linkage` checks what the dynamic loader follows (RUNPATH, NEEDED,
install names).  A program also opens paths of its own, and a build compiles
them in from its configure/CMake/meson settings: sysconfdir, datadir,
libexecdir, plugin and module dirs, a default PATH.  Configured with
``--prefix=$CVC_INSTALL_DIR``, every such path names the job's scratch install
dir, which exists on no consumer machine:

    openssh 10.4.1+cvc.1  bin/ssh       /tmp/cvcpkg-builder/cvcpkg-job-openssh-b19rylnt/
                                        cvcpkg-openssh-s1z7cp9s/install/etc/ssh/ssh_config
                          sbin/sshd     .../install/libexec/sshd-session

``/tmp`` is world-writable, so on a multi-user machine another local user can
create that directory and plant the file the program will read or run: a
config for ssh, a helper that a root sshd executes, a module that a library
dlopen()s.  Installed elsewhere, the program at best misses its files.

:func:`audit_tree` reads every staged file for the build's own directories and
for cvcpkg's scratch-dir names (see :data:`cvcpkg.linkage._CVCPKG_TEMP_COMPONENT`).
Only what a running program can see counts.  In ELF, Mach-O and PE/COFF
objects (and the members of ``ar`` archives) a match must sit in data the
program loads: debug info, symbol tables and other unloaded sections are
exempt, as are ``.dynstr`` (the loader paths there are linkage's to judge; the
rest is patchelf's dead copy of an old RUNPATH) and a PE's CodeView PDB path.
A compiled-in source file name (``__FILE__`` in an assert, a Rust panic
location, a .pyc's ``co_filename``) is exempt by its suffix.  Everything else
fails the pack unless a reviewed entry excuses the file: :data:`HARMLESS_FILES`
here, or the recipe's ``package.baked_path_allow`` (a glob and a reason).

Like :mod:`cvcpkg.linkage`, the object formats are parsed here in Python, so
the gate runs the same on every builder.
"""

from __future__ import annotations

import bisect
import fnmatch
import mmap
import os
import re
import struct
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

# ── What counts as a build path ─────────────────────────────────

# A path component from one of cvcpkg's mkdtemp calls, or the builder's work
# root; the bytes form of linkage._CVCPKG_TEMP_COMPONENT.  It catches a tree
# built in ANOTHER job (the build cache restores install trees) and a
# dependency's job dir that reached this bundle, where the exact dirs below
# cannot.
_TEMP_COMPONENT = (
    rb"(?P<named>(?<=[/\\])cvcpkg-(?:builder|[A-Za-z0-9_.+-]+?-[a-z0-9_]{8})(?=[/\\]))"
)

# Bytes that end a path inside a string: anything but printable ASCII (a
# marshal or ELF length prefix sits right before the string), whitespace,
# quotes, list separators, brackets.  ':' is one too (PATH lists, file:// URLs,
# "file.c:123"), except in a Windows drive letter.
_PATH_STOP = (
    frozenset(range(0x21)) | frozenset(range(0x7F, 0x100)) | frozenset(b"\"'`<>|;:,()[]{}=*?")
)
_MAX_TOKEN = 4096

# Suffixes of source files.  In object code such a path is a compiled-in file
# name (assert/log __FILE__, a Rust panic location, Go's pclntab, a .pyc's
# co_filename), printed and never opened.
SOURCE_SUFFIXES = frozenset(
    {
        ".c", ".cc", ".cpp", ".cxx", ".c++", ".h", ".hh", ".hpp", ".hxx", ".h++",
        ".inl", ".inc", ".ipp", ".tcc", ".tpp", ".txx", ".m", ".mm", ".s", ".S",
        ".asm", ".y", ".yy", ".l", ".ll", ".rs", ".go", ".f", ".f90", ".f95", ".f03",
        ".for", ".F", ".F90", ".cu", ".cuh", ".pyx", ".pxd", ".pxi", ".py", ".d",
        ".swift", ".zig", ".vala", ".cs", ".java", ".kt", ".cl", ".ispc", ".rl",
        ".gperf", ".re", ".def",
    }
)  # fmt: skip

# Rust string literals are not NUL-terminated, so a panic location runs into
# the next literal ("src/lib.rsregex"); VTK's tables do the same with C++
# file names.  Only the multi-letter suffixes are trusted this way: ".c"
# followed by a letter is also "loaders.cache".
_GLUED_SOURCE = re.compile(r"\.(?:rs|cc|cpp|cxx|hpp|hxx|hh|cu|cuh|go|inl|ipp)[A-Za-z_]")

#: Files whose build paths are reviewed as harmless for every recipe: glob
#: (fnmatch against the path relative to the bundle root) -> why.
HARMLESS_FILES: Mapping[str, str] = {
    "*.dist-info/direct_url.json": (
        "pip's PEP 610 record of the local wheel file it installed; metadata "
        "that pip freeze prints, never opened as a path"
    ),
    "share/doc/*": "documentation, read by people; a program never opens a path it quotes",
    "share/man/*": "manual pages, read by people; a program never opens a path they quote",
    "share/info/*": "info manuals, read by people; a program never opens a path they quote",
    "share/gtk-doc/*": "API documentation, read by people",
    "*.pdb": "a Windows debug symbol file, read by debuggers only",
    "*/.packlist": (
        "ExtUtils' list of the files a Perl module installed, read by "
        "ExtUtils::Installed; never executed or searched"
    ),
}

# What the first component under an install tree or prefix says a path is for,
# worst first (the report is sorted by this).
_CATEGORIES = (
    ("config", ("etc",)),
    ("executables", ("bin", "sbin", "libexec")),
    ("libraries and modules", ("lib", "lib32", "lib64", "Lib", "DLLs", "Frameworks")),
    ("state", ("var", "run", "com")),
    ("data", ("share", "include", "Library")),
)
_CATEGORY_RANK = {name: i for i, (name, _) in enumerate(_CATEGORIES)}
_PREFIX_CATEGORY = "prefix root or other"
_BUILD_TREE = "source or build tree"
_RANK_OTHER = len(_CATEGORIES)


@dataclass(frozen=True)
class Hit:
    """One build path in one staged file."""

    rel: str  # file, relative to the bundle root
    token: str  # the path as it appears in the file
    category: str  # config / executables / ... / source or build tree
    where: str = ""  # ELF section, Mach-O section, member name; "" in a plain file

    def __str__(self) -> str:
        where = f", {self.where}" if self.where else ""
        return f"  {self.rel}: {self.token[:200]} ({self.category}{where})"


@dataclass
class AuditResult:
    hits: list[Hit] = field(default_factory=list)
    files: int = 0
    # Exempt matches by reason ("debug info", "source file name", ...).
    exempt: dict[str, int] = field(default_factory=dict)
    # Files excused by HARMLESS_FILES / package.baked_path_allow, by glob.
    allowed: dict[str, list[str]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.hits


def _variants(d: str) -> set[str]:
    """The spellings of *d* a file may carry: as given, resolved, and, for a
    Windows path, with either separator and with doubled backslashes (a C or
    JSON string literal)."""
    out = {d.rstrip("/\\")}
    try:
        real = os.path.realpath(d)
        if real:
            out.add(real.rstrip("/\\"))
    except (OSError, ValueError):
        pass
    for v in list(out):
        if "\\" in v or re.match(r"^[A-Za-z]:", v):
            fwd = v.replace("\\", "/")
            back = v.replace("/", "\\")
            out |= {fwd, back, back.replace("\\", "\\\\")}
    return {v for v in out if len(v.strip("/\\")) > 1}


@dataclass(frozen=True)
class BuildDirs:
    """This build's directories, as the gate matches and names them.

    *install* are where installed files live while building (the install dir,
    the deps / build-tool / host-tool prefixes): a path under one names an
    installed file.  *scratch* hold everything else the job made (the work
    dir with its source and build trees, its TMPDIR).
    """

    install: tuple[str, ...] = ()
    scratch: tuple[str, ...] = ()

    @classmethod
    def of(cls, install: Iterable[Path | str | None], scratch: Iterable[Path | str | None] = ()):
        inst = {v for d in install if d for v in _variants(str(d))}
        scr = {v for d in scratch if d for v in _variants(str(d))} - inst
        # Longest first: an install dir inside the work dir must win.
        key = lambda s: (-len(s), s)  # noqa: E731
        return cls(tuple(sorted(inst, key=key)), tuple(sorted(scr, key=key)))

    def needles(self) -> list[bytes]:
        return [d.encode("utf-8", "surrogateescape") for d in (*self.install, *self.scratch)]


def _pattern(dirs: BuildDirs) -> re.Pattern[bytes]:
    alts = [re.escape(n) + rb"(?=[/\\]|[^A-Za-z0-9_.+-]|$)" for n in dirs.needles()]
    alts.append(_TEMP_COMPONENT)
    return re.compile(b"|".join(alts))


def _token_at(data, start: int, end: int, named: bool) -> tuple[int, str]:
    """The path around the match data[start:end], and where it starts.

    A build dir is absolute, so its path starts at the match.  A scratch-dir
    name (*named*) sits inside a path, which starts at its first separator:
    the byte before a string can be printable (a marshal length).
    """
    lo = start
    if named:
        while lo > 0 and start - lo < _MAX_TOKEN and data[lo - 1] not in _PATH_STOP:
            lo -= 1
        seps = [i for i in (data.find(b"/", lo, start), data.find(b"\\", lo, start)) if i != -1]
        lo = min(seps) if seps else start
    # A drive letter: "C:" before the path, itself at a boundary.
    if (
        lo >= 2
        and data[lo - 1] == 0x3A
        and chr(data[lo - 2]).isalpha()
        and (lo == 2 or data[lo - 3] in _PATH_STOP)
    ):
        lo -= 2
    hi = end
    while hi < len(data) and hi - end < _MAX_TOKEN and data[hi] not in _PATH_STOP:
        hi += 1
    return lo, bytes(data[lo:hi]).decode("utf-8", "replace")


def _norm(p: str) -> str:
    return p.replace("\\\\", "/").replace("\\", "/")


def categorize(token: str, dirs: BuildDirs) -> str:
    """What the path *token* names: an installed file's kind, or the build tree."""
    t = _norm(token)
    rest: str | None = None
    for d in dirs.install:
        nd = _norm(d)
        i = t.find(nd)
        if i != -1 and (len(t) == i + len(nd) or t[i + len(nd)] == "/"):
            rest = t[i + len(nd) :]
            break
    if rest is None:
        for d in dirs.scratch:
            if _norm(d) in t:
                return _BUILD_TREE
        # Another job's dirs: an install dir or a deps prefix by its name.
        comps = t.split("/")
        for i, c in enumerate(comps):
            if c == "install" and i and comps[i - 1].startswith("cvcpkg-"):
                rest = "/".join(comps[i + 1 :])
                break
            if c.startswith(("cvcpkg-prefix-", "cvcpkg-host-")):
                rest = "/".join(comps[i + 1 :])
                break
        if rest is None:
            return _BUILD_TREE
    first = rest.strip("/").split("/", 1)[0]
    for name, heads in _CATEGORIES:
        if first in heads:
            return name
    return _PREFIX_CATEGORY


# ── Which bytes of an object a program loads ────────────────────

# (start, end, label, counts): a match in a counting region is data the
# program sees; in a region that does not count, or outside every region of an
# object file, it is exempt under *label*.
_Region = tuple[int, int, str, bool]

_SHF_ALLOC = 0x2
_SHT_NOBITS = 8
_IMAGE_SCN_LNK_INFO = 0x200
_IMAGE_SCN_LNK_REMOVE = 0x800
_IMAGE_SCN_MEM_DISCARDABLE = 0x02000000
_COFF_MACHINES = frozenset({0x14C, 0x8664, 0xAA64, 0x1C0, 0x1C4, 0xA641, 0xA64E, 0x200})
_MACHO_MAGICS = {b"\xcf\xfa\xed\xfe": ("<", 64), b"\xce\xfa\xed\xfe": ("<", 32),
                 b"\xfe\xed\xfa\xcf": (">", 64), b"\xfe\xed\xfa\xce": (">", 32)}  # fmt: skip
_MACHO_UNLOADED_SEGMENTS = frozenset({"__DWARF", "__LINKEDIT"})
_S_ZEROFILL_TYPES = frozenset({0x1, 0xC, 0x12})
# Sections holding GPU code the CUDA driver loads: the paths in it are the
# device code's line info (PTX .file directives), never opened by the host.
_DEVICE_CODE = frozenset({".nv_fatbin", "__nv_relfatbin", ".nvFatBinSegment"})
_AR_SYMBOL_TABLES = frozenset(
    {"/", "//", "/SYM64/", "__.SYMDEF", "__.SYMDEF SORTED", "ARFILENAMES/"}
)


def _cstr(data, off: int, limit: int = 256) -> str:
    end = data.find(b"\x00", off, off + limit)
    return bytes(data[off : end if end != -1 else off + limit]).decode("latin-1")


def _elf_regions(data, base: int, size: int) -> list[_Region] | None:
    if size < 64 or data[base : base + 4] != b"\x7fELF":
        return None
    is64 = data[base + 4] == 2
    e = "<" if data[base + 5] == 1 else ">"
    if is64:
        (shoff,) = struct.unpack_from(e + "Q", data, base + 0x28)
        shentsize, shnum, shstrndx = struct.unpack_from(e + "HHH", data, base + 0x3A)
        fmt = e + "IIQQQQ"
    else:
        (shoff,) = struct.unpack_from(e + "I", data, base + 0x20)
        shentsize, shnum, shstrndx = struct.unpack_from(e + "HHH", data, base + 0x2E)
        fmt = e + "IIIIII"
    if not shoff or not shnum or shoff + shnum * shentsize > size or shstrndx >= shnum:
        return []  # no section headers: the whole object counts
    secs = []
    for i in range(shnum):
        name, typ, flags, _addr, off, sz = struct.unpack_from(
            fmt, data, base + shoff + i * shentsize
        )
        secs.append((name, typ, flags, off, sz))
    stroff = secs[shstrndx][3]
    out: list[_Region] = []
    for name, typ, flags, off, sz in secs:
        if typ == _SHT_NOBITS or not sz or off + sz > size:
            continue
        nm = _cstr(data, base + stroff + name)
        counts = bool(flags & _SHF_ALLOC) and nm != ".dynstr" and nm not in _DEVICE_CODE
        label = nm if counts else ("debug info" if "debug" in nm else f"unloaded section {nm}")
        if nm == ".dynstr":
            label = "ELF .dynstr (loader paths are the linkage gate's)"
        elif nm in _DEVICE_CODE:
            label = "CUDA device code"
        out.append((base + off, base + off + sz, label, counts))
    return out


def _macho_regions(data, base: int, size: int) -> list[_Region] | None:
    magic = bytes(data[base : base + 4])
    if magic not in _MACHO_MAGICS or size < 32:
        return None
    e, bits = _MACHO_MAGICS[magic]
    ncmds, sizeofcmds = struct.unpack_from(e + "II", data, base + 16)
    off = base + (32 if bits == 64 else 28)
    end = off + sizeofcmds
    if end > base + size:
        return []
    out: list[_Region] = []
    for _ in range(ncmds):
        if off + 8 > end:
            break
        cmd, cmdsize = struct.unpack_from(e + "II", data, off)
        if cmdsize < 8:
            break
        if cmd in (0x1, 0x19):  # LC_SEGMENT, LC_SEGMENT_64
            is64 = cmd == 0x19
            nsects = struct.unpack_from(e + "I", data, off + (64 if is64 else 48))[0]
            s = off + (72 if is64 else 56)
            for _i in range(nsects):
                sect, seg = _cstr(data, s, 16), _cstr(data, s + 16, 16)
                if is64:
                    sz, soff = struct.unpack_from(e + "QI", data, s + 40)
                    flags = struct.unpack_from(e + "I", data, s + 64)[0]
                    s += 80
                else:
                    sz, soff = struct.unpack_from(e + "II", data, s + 36)
                    flags = struct.unpack_from(e + "I", data, s + 56)[0]
                    s += 68
                if not sz or (flags & 0xFF) in _S_ZEROFILL_TYPES or soff + sz > size:
                    continue
                counts = seg not in _MACHO_UNLOADED_SEGMENTS
                label = f"{seg},{sect}" if counts else "debug info or symbol table"
                out.append((base + soff, base + soff + sz, label, counts))
        off += cmdsize
    return out


def _macho_fat_regions(data, size: int) -> list[_Region] | None:
    if size < 8 or bytes(data[:4]) not in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"):
        return None
    is64 = data[3] == 0xBF
    (n,) = struct.unpack_from(">I", data, 4)
    if not 0 < n < 20:  # a Java class file has the same magic
        return None
    out: list[_Region] = []
    for i in range(n):
        if is64:
            _ct, _cs, off, sz = struct.unpack_from(">iiQQ", data, 8 + i * 32)
        else:
            _ct, _cs, off, sz = struct.unpack_from(">iiII", data, 8 + i * 20)
        if off + sz > size:
            return None
        sub = _macho_regions(data, off, sz)
        if sub is None:
            return None
        out += sub or [(off, off + sz, "Mach-O slice", True)]
    return out


def _coff_sections(data, base: int, size: int, table: int, nsec: int) -> list[_Region] | None:
    if nsec > 65535 or table + nsec * 40 > base + size:
        return None
    out: list[_Region] = []
    for i in range(nsec):
        s = table + i * 40
        name = _cstr(data, s, 8)
        raw_size, raw_ptr = struct.unpack_from("<II", data, s + 16)
        (chars,) = struct.unpack_from("<I", data, s + 36)
        if not raw_size or not raw_ptr or raw_ptr + raw_size > size:
            continue
        unloaded = chars & (
            _IMAGE_SCN_MEM_DISCARDABLE | _IMAGE_SCN_LNK_INFO | _IMAGE_SCN_LNK_REMOVE
        )
        counts = not unloaded and not name.startswith(".debug")
        label = name if counts else "debug info or linker data"
        out.append((base + raw_ptr, base + raw_ptr + raw_size, label, counts))
    return out


def _pe_regions(data, base: int, size: int) -> list[_Region] | None:
    if size < 0x40 or data[base : base + 2] != b"MZ":
        return None
    (lfanew,) = struct.unpack_from("<I", data, base + 0x3C)
    if lfanew + 24 > size or data[base + lfanew : base + lfanew + 4] != b"PE\0\0":
        return None
    coff = base + lfanew + 4
    (nsec,) = struct.unpack_from("<H", data, coff + 2)
    (opt,) = struct.unpack_from("<H", data, coff + 16)
    return _coff_sections(data, base, size, coff + 20 + opt, nsec) or []


def _coff_obj_regions(data, base: int, size: int) -> list[_Region] | None:
    if size < 20:
        return None
    sig1, sig2 = struct.unpack_from("<HH", data, base)
    if sig1 == 0 and sig2 == 0xFFFF:  # bigobj (or a short import record)
        if size < 56:
            return None
        (version,) = struct.unpack_from("<H", data, base + 4)
        if version < 2:
            return [(base, base + size, "import record", False)]
        (nsec,) = struct.unpack_from("<I", data, base + 44)
        return _coff_sections(data, base, size, base + 56, nsec)
    machine, nsec = struct.unpack_from("<HH", data, base)
    if machine not in _COFF_MACHINES:
        return None
    (opt,) = struct.unpack_from("<H", data, base + 16)
    return _coff_sections(data, base, size, base + 20 + opt, nsec)


def _leb128(data, off: int, end: int) -> tuple[int, int]:
    value = shift = 0
    while off < end:
        b = data[off]
        off += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, off
        shift += 7
    raise ValueError("truncated LEB128")


def _wasm_regions(data, base: int, size: int) -> list[_Region] | None:
    """A WebAssembly module: its data (and code) count, custom sections
    (DWARF, names, producers, linking metadata) do not."""
    if size < 8 or bytes(data[base : base + 4]) != b"\0asm":
        return None
    off, end = base + 8, base + size
    out: list[_Region] = []
    try:
        while off < end:
            sid = data[off]
            length, start = _leb128(data, off + 1, end)
            if start + length > end:
                return []
            if sid == 0:
                nlen, npos = _leb128(data, start, start + length)
                nm = bytes(data[npos : npos + nlen]).decode("latin-1")
                out.append(
                    (
                        start,
                        start + length,
                        "debug info" if nm.startswith(".debug") else f"wasm custom section {nm}",
                        False,
                    )
                )
            else:
                out.append((start, start + length, f"wasm section {sid}", True))
            off = start + length
    except ValueError:
        return []
    return out


def _object_regions(data, base: int, size: int, name: str = "") -> list[_Region] | None:
    for parse in (_elf_regions, _macho_regions, _pe_regions, _wasm_regions):
        r = parse(data, base, size)
        if r is not None:
            return r
    if name.lower().endswith((".o", ".obj")):
        return _coff_obj_regions(data, base, size)
    return None


def _ar_regions(data, size: int) -> list[_Region] | None:
    if size < 8 or bytes(data[:8]) != b"!<arch>\n":
        return None
    out: list[_Region] = []
    off = 8
    longnames = b""
    while off + 60 <= size:
        hdr = bytes(data[off : off + 60])
        if hdr[58:60] != b"`\n":
            return None
        raw_name = hdr[:16].decode("latin-1").rstrip()
        try:
            msize = int(hdr[48:58].decode("latin-1").strip() or 0)
        except ValueError:
            return None
        start, end = off + 60, off + 60 + msize
        if end > size:
            return None
        name = raw_name
        if raw_name.startswith("#1/"):  # BSD: the name leads the data
            n = int(raw_name[3:] or 0)
            name = bytes(data[start : start + n]).rstrip(b"\0").decode("latin-1")
            start += n
        elif raw_name.startswith("/") and raw_name[1:].isdigit() and longnames:
            i = int(raw_name[1:])
            j = longnames.find(b"/\n", i)
            name = longnames[i : j if j != -1 else None].decode("latin-1")
        elif raw_name.endswith("/") and raw_name not in _AR_SYMBOL_TABLES:
            name = raw_name[:-1]
        if raw_name == "//":
            longnames = bytes(data[start:end])
        if raw_name in _AR_SYMBOL_TABLES or name in _AR_SYMBOL_TABLES:
            out.append((start, end, "archive symbol table", False))
        else:
            sub = _object_regions(data, start, end - start, name)
            if sub is None:
                out.append((start, end, f"member {name}", True))
            else:
                out.append((start, end, "object data outside its sections", False))
                out += [(a, b, f"{name} {lab}" if c else lab, c) for a, b, lab, c in sub]
        off = end + (end & 1)
    return out


def regions(data, name: str = "") -> list[_Region] | None:
    """The regions of an object file or archive, or None for any other file."""
    size = len(data)
    r = _ar_regions(data, size)
    if r is None:
        r = _macho_fat_regions(data, size)
    if r is None:
        r = _object_regions(data, 0, size, name)
    return r


def _region_lookup(regs: list[_Region]):
    """A function from offset to (label, counts) -- innermost region wins."""
    # Sorted by start, then by length descending, so the last region starting
    # at or before an offset that still contains it is the innermost.
    regs = sorted(regs, key=lambda r: (r[0], -(r[1] - r[0])))
    starts = [r[0] for r in regs]

    def lookup(pos: int) -> tuple[str, bool] | None:
        i = bisect.bisect_right(starts, pos)
        best = None
        for a, b, label, counts in reversed(regs[max(0, i - 64) : i]):
            if a <= pos < b and (best is None or b - a < best[0]):
                best = (b - a, label, counts)
        return None if best is None else (best[1], best[2])

    return lookup


# marshal's string types, with or without FLAG_REF (0x80): short ASCII has a
# 1-byte length, the rest a 4-byte little-endian one.
_MARSHAL_SHORT = frozenset(b"zZ")
_MARSHAL_LONG = frozenset(b"aAut")


def _pyc_string_end(data, lo: int) -> int | None:
    """Where the marshal string starting at *lo* ends, or None if none does.

    A .pyc's strings are length-prefixed, and the byte after one is the next
    object's type, often printable ('r' for a back-reference), so the path
    cannot be ended by what follows it.
    """
    if lo >= 2 and data[lo - 2] & 0x7F in _MARSHAL_SHORT and data[lo - 1]:
        return lo + data[lo - 1]
    if lo >= 5 and data[lo - 5] & 0x7F in _MARSHAL_LONG:
        n = int.from_bytes(bytes(data[lo - 4 : lo]), "little")
        if 0 < n <= _MAX_TOKEN and lo + n <= len(data):
            return lo + n
    return None


def _is_rsds_pdb_path(data, lo: int) -> bool:
    """A PE's CodeView record: "RSDS", GUID, age, then the PDB path."""
    return lo >= 24 and bytes(data[lo - 24 : lo - 20]) == b"RSDS"


# ── The walk ────────────────────────────────────────────────────


def iter_files(root: Path) -> Iterator[tuple[Path, str]]:
    """Every regular file under *root* (not symlinks), skipping the top-level
    ``src/`` of staged source packages (see linkage.iter_objects)."""
    for dirpath, dirs, names in os.walk(root):
        if Path(dirpath) == Path(root) and "src" in dirs:
            dirs.remove("src")
        dirs.sort()
        for name in sorted(names):
            p = Path(dirpath) / name
            if p.is_symlink() or not p.is_file():
                continue
            yield p, p.relative_to(root).as_posix()


def _matching_glob(rel: str, globs: Iterable[str]) -> str | None:
    for g in globs:
        if fnmatch.fnmatchcase(rel, g) or fnmatch.fnmatchcase(rel, g.rstrip("/") + "/*"):
            return g
    return None


def scan_file(path: Path, rel: str, dirs: BuildDirs, pattern: re.Pattern[bytes] | None = None):
    """(hits, exempt-reasons) for one file."""
    pattern = pattern or _pattern(dirs)
    hits: list[Hit] = []
    exempt: list[str] = []
    try:
        size = path.stat().st_size
        if not size:
            return hits, exempt
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            # Cheap pre-check: every needle, then the scratch-dir name.
            if data.find(b"cvcpkg-") == -1 and not any(
                data.find(n) != -1 for n in dirs.needles() if b"cvcpkg-" not in n
            ):
                return hits, exempt
            lookup = None
            is_object = False
            regs = regions(data, path.name)
            if regs is not None:
                is_object = True
                lookup = _region_lookup(regs) if regs else None
            is_pyc = path.suffix == ".pyc"
            seen: set[tuple[str, str]] = set()
            for m in pattern.finditer(data):
                lo, token = _token_at(data, m.start(), m.end(), m.group("named") is not None)
                if is_pyc:
                    end = _pyc_string_end(data, lo)
                    if end is not None and end >= m.end():
                        token = bytes(data[lo:end]).decode("utf-8", "replace")
                where = ""
                if is_object:
                    if _is_rsds_pdb_path(data, lo):
                        exempt.append("PE debug directory (PDB path)")
                        continue
                    if lookup is not None:
                        found = lookup(m.start())
                        if found is None:
                            exempt.append("object data outside its sections")
                            continue
                        where, counts = found
                        if not counts:
                            exempt.append(where)
                            continue
                if (is_object or is_pyc) and _has_source_suffix(token):
                    exempt.append("source file name")
                    continue
                key = (token, where)
                if key in seen:
                    continue
                seen.add(key)
                hits.append(Hit(rel, token, categorize(token, dirs), where))
    except (OSError, ValueError):
        return hits, exempt
    return hits, exempt


def _has_source_suffix(token: str) -> bool:
    base = _norm(token).rsplit("/", 1)[-1]
    dot = base.rfind(".")
    if dot > 0 and base[dot:] in SOURCE_SUFFIXES:
        return True
    m = _GLUED_SOURCE.search(base)
    return m is not None and m.start() > 0


def audit_tree(
    root: Path,
    dirs: BuildDirs,
    allow: Mapping[str, str] | None = None,
) -> AuditResult:
    """Every build path in a staged bundle that a program could open.

    *allow* is the recipe's ``package.baked_path_allow`` (glob -> reason);
    :data:`HARMLESS_FILES` applies to every recipe.
    """
    result = AuditResult()
    pattern = _pattern(dirs)
    globs = {**HARMLESS_FILES, **(allow or {})}
    for path, rel in iter_files(root):
        result.files += 1
        hits, exempt = scan_file(path, rel, dirs, pattern)
        for reason in exempt:
            result.exempt[reason] = result.exempt.get(reason, 0) + 1
        if not hits:
            continue
        g = _matching_glob(rel, globs)
        if g is not None:
            result.allowed.setdefault(g, []).append(rel)
            continue
        result.hits += hits
    result.hits.sort(key=lambda h: (_CATEGORY_RANK.get(h.category, _RANK_OTHER), h.rel, h.token))
    return result


def format_hits(hits: Sequence[Hit], limit: int = 40) -> str:
    lines = [str(h) for h in hits[:limit]]
    if len(hits) > limit:
        lines.append(f"  ... and {len(hits) - limit} more")
    return "\n".join(lines)


def summarize_exempt(result: AuditResult) -> str:
    parts = [f"{n} {reason}" for reason, n in sorted(result.exempt.items(), key=lambda kv: -kv[1])]
    parts += [f"{len(v)} file(s) allowed by {g}" for g, v in sorted(result.allowed.items())]
    return "; ".join(parts)
