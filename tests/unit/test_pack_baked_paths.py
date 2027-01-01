"""Pack refuses files with the build's directories compiled in (cvcpkg.baked_paths)."""

from __future__ import annotations

import importlib._bootstrap_external as _bx
import shutil
import struct
from pathlib import Path

import pytest
import yaml

from cvcpkg import baked_paths as bp
from cvcpkg import validation
from cvcpkg.builder import PackError, Recipe, check_baked_paths, stage_bundle

JOB = "/tmp/cvcpkg-builder/cvcpkg-job-demo-b19rylnt"
WORK = f"{JOB}/cvcpkg-demo-s1z7cp9s"
INSTALL = f"{WORK}/install"
DEPS = f"{JOB}/cvcpkg-prefix-demo-vek8hxz7"
DIRS = bp.BuildDirs.of([INSTALL, DEPS], [WORK])


def _bundle(platform="linux"):
    return {"name": "demo", "platform": platform, "arch": "x86_64"}


def _write(root: Path, rel: str, data: bytes | str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    p.write_bytes(data)
    return p


# ── Object-file fixtures: just the headers and sections the gate reads ──


def _elf(sections: list[tuple[str, int, bytes]], *, bits: int = 64) -> bytes:
    """An ELF whose sections are (name, flags, data); SHF_ALLOC is 0x2."""
    is64 = bits == 64
    names = b"\0" + b"".join(n.encode() + b"\0" for n, _f, _d in sections) + b".shstrtab\0"
    ehsize = 64 if is64 else 52
    body = bytearray()
    offs = []
    for _n, _f, d in sections:
        offs.append(ehsize + len(body))
        body += d
    shstr_off = ehsize + len(body)
    body += names
    while (ehsize + len(body)) % 8:
        body += b"\0"
    shoff = ehsize + len(body)
    shentsize = 64 if is64 else 40
    shnum = len(sections) + 2
    if is64:
        hdr = (
            b"\x7fELF\x02\x01\x01"
            + b"\0" * 9
            + struct.pack(
                "<HHIQQQIHHHHHH",
                1,
                62,
                1,
                0,
                0,
                shoff,
                0,
                ehsize,
                0,
                0,
                shentsize,
                shnum,
                shnum - 1,
            )
        )
        sh = lambda nm, typ, fl, off, sz: struct.pack(  # noqa: E731
            "<IIQQQQIIQQ", nm, typ, fl, 0, off, sz, 0, 0, 1, 0
        )
    else:
        hdr = (
            b"\x7fELF\x01\x01\x01"
            + b"\0" * 9
            + struct.pack(
                "<HHIIIIIHHHHHH", 1, 3, 1, 0, 0, shoff, 0, ehsize, 0, 0, shentsize, shnum, shnum - 1
            )
        )
        sh = lambda nm, typ, fl, off, sz: struct.pack(  # noqa: E731
            "<IIIIIIIIII", nm, typ, fl, 0, off, sz, 0, 0, 1, 0
        )
    table = sh(0, 0, 0, 0, 0)
    pos = 1
    for (n, f, d), off in zip(sections, offs, strict=True):
        table += sh(pos, 1, f, off, len(d))
        pos += len(n) + 1
    table += sh(pos, 3, 0, shstr_off, len(names))
    return bytes(hdr) + bytes(body) + table


def _macho(sections: list[tuple[str, str, bytes]]) -> bytes:
    """A 64-bit Mach-O with one LC_SEGMENT_64 per (segment, section, data)."""
    ncmds = len(sections)
    cmdsize = 72 + 80
    data_off = 32 + ncmds * cmdsize
    cmds = b""
    blobs = b""
    for seg, sect, d in sections:
        off = data_off + len(blobs)
        s = struct.pack(
            "<16s16sQQIIIIIII", sect.encode(), seg.encode(), 0, len(d), off, 0, 0, 0, 0, 0, 0
        )
        s += b"\0" * (80 - len(s))
        c = struct.pack(
            "<II16sQQQQiiII", 0x19, cmdsize, seg.encode(), 0, 0, off, len(d), 7, 7, 1, 0
        )
        cmds += c + s
        blobs += d
    hdr = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x01000007, 3, 2, ncmds, len(cmds), 0, 0)
    return hdr + cmds + blobs


def _pe(sections: list[tuple[str, int, bytes]]) -> bytes:
    """A PE image whose sections are (name, characteristics, raw data)."""
    lfanew = 0x40
    opt = 0xF0
    nsec = len(sections)
    table_off = lfanew + 4 + 20 + opt
    raw = table_off + nsec * 40
    dos = b"MZ" + b"\0" * 0x3A + struct.pack("<I", lfanew)
    coff = b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, nsec, 0, 0, 0, opt, 0x22)
    table = b""
    blobs = b""
    for name, chars, d in sections:
        table += struct.pack(
            "<8sIIIIIIHHI",
            name.encode(),
            len(d),
            0x1000,
            len(d),
            raw + len(blobs),
            0,
            0,
            0,
            0,
            chars,
        )
        blobs += d
    return dos + coff + b"\0" * opt + table + blobs


def _ar(members: list[tuple[str, bytes]]) -> bytes:
    out = b"!<arch>\n"
    for name, d in members:
        out += f"{name + '/':<16}{0:<12}{0:<6}{0:<6}{644:<8}{len(d):<10}`\n".encode() + d
        if len(d) % 2:
            out += b"\n"
    return out


def _s(text: str) -> bytes:
    return text.encode() + b"\0"


ALLOC = 0x2


# ── The class of bug: runtime paths into the job ──


@pytest.mark.parametrize(
    "suffix,category",
    [
        ("etc/ssh/ssh_config", "config"),
        ("libexec/sshd-session", "executables"),
        ("lib/gdk-pixbuf-2.0/2.10.0/loaders", "libraries and modules"),
        ("share/icons", "data"),
        ("var/run", "state"),
    ],
)
def test_a_runtime_path_in_rodata_fails_the_pack(tmp_path, suffix, category):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s(f"{INSTALL}/{suffix}"))]))
    with pytest.raises(PackError, match="compiled in") as exc:
        check_baked_paths(tmp_path, _bundle(), install_dirs=[INSTALL, DEPS], scratch_dirs=[WORK])
    assert f"bin/demo: {INSTALL}/{suffix} ({category}, .rodata)" in str(exc.value)


def test_a_path_list_is_split_into_its_paths(tmp_path):
    # libXcursor's icon search path: every entry is judged on its own.
    s = f"~/.icons:{INSTALL}/share/icons:{INSTALL}/share/pixmaps"
    _write(tmp_path, "lib/libXcursor.so.1", _elf([(".rodata", ALLOC, _s(s))]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert [h.token for h in r.hits] == [f"{INSTALL}/share/icons", f"{INSTALL}/share/pixmaps"]


def test_another_jobs_dirs_are_caught_by_name(tmp_path):
    # The build cache restores trees built in other jobs: no exact dir matches.
    other = "/tmp/cvcpkg-builder/cvcpkg-job-openssh-b19rylnt/cvcpkg-openssh-s1z7cp9s/install"
    _write(tmp_path, "bin/ssh", _elf([(".rodata", ALLOC, _s(f"{other}/etc/ssh/ssh_config"))]))
    r = bp.audit_tree(tmp_path, bp.BuildDirs())
    assert [(h.token, h.category) for h in r.hits] == [(f"{other}/etc/ssh/ssh_config", "config")]


def test_a_user_prefix_without_a_cvcpkg_name_is_matched_exactly(tmp_path):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s("/opt/build-prefix/share/demo"))]))
    r = bp.audit_tree(tmp_path, bp.BuildDirs.of(["/opt/build-prefix"]))
    assert [h.category for h in r.hits] == ["data"]
    assert bp.audit_tree(tmp_path, bp.BuildDirs()).ok


def test_a_longer_sibling_dir_is_not_a_match(tmp_path):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s("/opt/build-prefix2/share"))]))
    assert bp.audit_tree(tmp_path, bp.BuildDirs.of(["/opt/build-prefix"])).ok


def test_scripts_and_metadata_count_everywhere(tmp_path):
    _write(tmp_path, "bin/demo-config", f"#!/bin/sh\necho {INSTALL}/include\n")
    _write(tmp_path, "lib/libdemo.la", f"libdir='{INSTALL}/lib'\n")
    _write(tmp_path, "share/thumbnailers/demo.thumbnailer", f"Exec={INSTALL}/bin/demo -s %s\n")
    r = bp.audit_tree(tmp_path, DIRS)
    assert sorted(h.rel for h in r.hits) == [
        "bin/demo-config",
        "lib/libdemo.la",
        "share/thumbnailers/demo.thumbnailer",
    ]


def test_a_windows_path_in_either_spelling(tmp_path):
    job = r"C:\cvb\cvcpkg-job-demo-6g8q6v_y\cvcpkg-demo-hm_lc9i4\install"
    dirs = bp.BuildDirs.of([job])
    _write(
        tmp_path,
        "etc/a.json",
        '{"d": "C:\\\\cvb\\\\cvcpkg-job-demo-6g8q6v_y\\\\cvcpkg-demo-hm_lc9i4\\\\install\\\\etc"}',
    )
    _write(
        tmp_path,
        "etc/b.cmake",
        'set(D "C:/cvb/cvcpkg-job-demo-6g8q6v_y/cvcpkg-demo-hm_lc9i4/install/etc")',
    )
    r = bp.audit_tree(tmp_path, dirs)
    assert sorted(h.rel for h in r.hits) == ["etc/a.json", "etc/b.cmake"]
    assert {h.category for h in r.hits} == {"config"}


def test_the_build_tree_is_reported_as_such(tmp_path):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s(f"{WORK}/src/data/fonts"))]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert [h.category for h in r.hits] == ["source or build tree"]


# ── What a running program never sees ──


def test_debug_info_and_unloaded_sections_are_exempt(tmp_path):
    _write(
        tmp_path,
        "lib/libdemo.so",
        _elf(
            [
                (".text", ALLOC | 0x4, b"\x90" * 16),
                (".debug_line_str", 0, _s(f"{WORK}/build")),
                (".comment", 0, _s(f"{INSTALL}/etc")),
                (".dynstr", ALLOC, _s(f"$ORIGIN:{DEPS}/lib")),
            ]
        ),
    )
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok
    assert r.exempt["debug info"] == 1
    assert r.exempt["unloaded section .comment"] == 1
    assert any(".dynstr" in k for k in r.exempt)


def test_a_32_bit_elf(tmp_path):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s(f"{INSTALL}/etc"))], bits=32))
    _write(tmp_path, "bin/demo2", _elf([(".debug_str", 0, _s(f"{INSTALL}/etc"))], bits=32))
    assert [h.rel for h in bp.audit_tree(tmp_path, DIRS).hits] == ["bin/demo"]


def test_compiled_in_source_file_names_are_exempt(tmp_path):
    rodata = (
        _s(f"failed in '{WORK}/src/src/os/unix/pa_unix_util.c', line: 441")
        + _s(f"{DEPS}/include/python3.12/object.h")
        + _s(f"{WORK}/cargo/registry/src/index/serde-1.0.0/src/de.rs")
    )
    _write(tmp_path, "lib/libportaudio.so", _elf([(".rodata", ALLOC, rodata)]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok and r.exempt["source file name"] == 3


def test_a_source_suffix_in_a_text_file_still_counts(tmp_path):
    _write(tmp_path, "lib/cmake/demo/demoTargets.cmake", f'set(SRC "{WORK}/src/demo.c")\n')
    assert not bp.audit_tree(tmp_path, DIRS).ok


def test_a_pyc_co_filename_is_exempt_but_a_path_constant_is_not(tmp_path):
    src = f"{INSTALL}/lib/python3.12/site-packages/demo.py"
    code = compile("X = 1\n", src, "exec")
    _write(tmp_path, "lib/python3.12/site-packages/__pycache__/demo.cpython-312.pyc",
           bytes(_bx._code_to_hash_pyc(code, b"\0" * 8, checked=True)))  # fmt: skip
    assert bp.audit_tree(tmp_path, DIRS).ok
    code = compile(f"DATA = {INSTALL + '/share/demo'!r}\n", "demo.py", "exec")
    _write(tmp_path, "lib/python3.12/site-packages/__pycache__/data.cpython-312.pyc",
           bytes(_bx._code_to_hash_pyc(code, b"\0" * 8, checked=True)))  # fmt: skip
    r = bp.audit_tree(tmp_path, DIRS)
    assert [(h.token, h.category) for h in r.hits] == [(f"{INSTALL}/share/demo", "data")]


def test_a_pyc_filename_followed_by_a_printable_marshal_byte(tmp_path):
    # co_filename is followed by the next object's type byte, here a
    # back-reference ('r' + index): printable, so only marshal's length ends it.
    for length in (40, 300):  # short ASCII and long string forms
        src = f"{INSTALL}/lib/python3.11/site-packages/{'d' * length}.py"
        code = compile("def f():\n    return 1\n", src, "exec")
        _write(tmp_path, f"lib/__pycache__/m{length}.cpython-311.pyc",
               bytes(_bx._code_to_hash_pyc(code, b"\0" * 8, checked=True)))  # fmt: skip
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok and r.exempt["source file name"] >= 2


def test_macho_cstring_counts_dwarf_and_linkedit_do_not(tmp_path):
    _write(tmp_path, "bin/demo", _macho([("__TEXT", "__cstring", _s(f"{INSTALL}/etc/demo.conf"))]))
    _write(tmp_path, "lib/libquiet.dylib", _macho([
        ("__DWARF", "__debug_str", _s(f"{WORK}/build")),
        ("__LINKEDIT", "", _s(f"{WORK}/build/demo.o")),
    ]))  # fmt: skip
    r = bp.audit_tree(tmp_path, DIRS)
    assert [(h.rel, h.where) for h in r.hits] == [("bin/demo", "__TEXT,__cstring")]


def test_a_universal_macho(tmp_path):
    slice_ = _macho([("__TEXT", "__cstring", _s(f"{INSTALL}/etc"))])
    fat = struct.pack(">II", 0xCAFEBABE, 1) + struct.pack(
        ">iiIII", 0x01000007, 3, 4096, len(slice_), 12
    )
    fat += b"\0" * (4096 - len(fat)) + slice_
    _write(tmp_path, "bin/demo", fat)
    assert [h.where for h in bp.audit_tree(tmp_path, DIRS).hits] == ["__TEXT,__cstring"]


def test_pe_rdata_counts_but_the_pdb_path_and_discardable_sections_do_not(tmp_path):
    rsds = b"RSDS" + b"\x11" * 16 + struct.pack("<I", 1) + _s(f"{WORK}\\build\\demo.pdb")
    _write(
        tmp_path,
        "bin/quiet.dll",
        _pe([(".rdata", 0x40000040, rsds), ("/4", 0x42000040, _s(f"{WORK}/x"))]),
    )
    _write(tmp_path, "bin/demo.exe", _pe([(".rdata", 0x40000040, _s(f"{INSTALL}/etc/demo"))]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert [(h.rel, h.where) for h in r.hits] == [("bin/demo.exe", ".rdata")]
    assert r.exempt["PE debug directory (PDB path)"] == 1


def test_static_archive_members_are_judged_like_objects(tmp_path):
    quiet = _elf(
        [(".debug_str", 0, _s(f"{WORK}/build")), (".rodata", ALLOC, _s(f"{WORK}/src/a.c"))]
    )
    loud = _elf([(".rodata", ALLOC, _s(f"{INSTALL}/share/demo"))])
    _write(tmp_path, "lib/libquiet.a", _ar([("a.o", quiet)]))
    _write(tmp_path, "lib/libloud.a", _ar([("a.o", quiet), ("b.o", loud)]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert [(h.rel, h.where) for h in r.hits] == [("lib/libloud.a", "b.o .rodata")]


def test_an_object_without_section_headers_counts_whole(tmp_path):
    e = bytearray(_elf([(".debug_str", 0, _s(f"{INSTALL}/etc"))]))
    e[0x28:0x30] = b"\0" * 8  # e_shoff = 0, as sstrip leaves it
    _write(tmp_path, "bin/demo", bytes(e))
    assert not bp.audit_tree(tmp_path, DIRS).ok


# ── Reviewed allow-lists ──


def test_pip_direct_url_json_is_harmless_everywhere(tmp_path):
    _write(
        tmp_path,
        "lib/python3.12/site-packages/demo-1.0.dist-info/direct_url.json",
        f'{{"url": "file://{WORK}/dist/demo-1.0-py3-none-any.whl"}}',
    )
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok and list(r.allowed) == ["*.dist-info/direct_url.json"]


def test_recipe_allow_excuses_a_file_and_only_that_file(tmp_path):
    _write(tmp_path, "share/doc/demo/build.log", f"configured in {WORK}\n")
    _write(tmp_path, "etc/demo.conf", f"plugins={INSTALL}/lib/demo\n")
    allow = {"share/doc/demo/*": "the build log, shipped as documentation"}
    with pytest.raises(PackError) as exc:
        check_baked_paths(
            tmp_path, _bundle(), install_dirs=[INSTALL], scratch_dirs=[WORK], allow=allow
        )
    assert "etc/demo.conf" in str(exc.value) and "build.log" not in str(exc.value)


def test_top_level_src_of_a_source_package_is_not_read(tmp_path):
    _write(tmp_path, "src/demo/configure.log", f"prefix {INSTALL}\n")
    assert bp.audit_tree(tmp_path, DIRS).ok


def test_a_clean_tree_passes_and_says_so(tmp_path, capsys):
    _write(tmp_path, "bin/demo", _elf([(".rodata", ALLOC, _s("/etc/demo.conf"))]))
    _write(tmp_path, "share/doc/demo/README", "see /tmp/demo for scratch files\n")
    check_baked_paths(tmp_path, _bundle(), install_dirs=[INSTALL], scratch_dirs=[WORK])
    assert "no build paths compiled in — 2 file(s) checked" in capsys.readouterr().out


# ── Wiring ──


def _manifest():
    return {"bundle": _bundle()}


def test_stage_bundle_runs_the_gate(tmp_path):
    install = tmp_path / "cvcpkg-demo-s1z7cp9s" / "install"
    _write(install, "bin/demo", _elf([(".rodata", ALLOC, _s(f"{install}/etc/demo.conf"))]))
    with pytest.raises(PackError, match="compiled in"):
        stage_bundle(install, _manifest(), tmp_path / "staging")


def test_stage_bundle_from_prefix_looks_for_scratch_names_only(tmp_path):
    prefix = tmp_path / "myprefix"
    _write(prefix, "etc/demo.conf", f"home={prefix}/share/demo\n")
    stage_bundle(
        prefix, _manifest(), tmp_path / "staging", temp_prefixes=(prefix,), check_build_dirs=False
    )
    _write(prefix, "etc/other.conf", f"home={INSTALL}/share/demo\n")
    shutil.rmtree(tmp_path / "staging")
    with pytest.raises(PackError, match="etc/other.conf"):
        stage_bundle(
            prefix,
            _manifest(),
            tmp_path / "staging",
            temp_prefixes=(prefix,),
            check_build_dirs=False,
        )


def _recipe_dir(tmp_path, package_extra: dict) -> Path:
    d = tmp_path / "demo"
    d.mkdir()
    (d / "build.sh").write_text("#!/bin/sh\n")
    doc = {
        "schema_version": 1,
        "recipe": {"name": "demo", "upstream_version": "1.0", "cvc_revision": 1,
                   "description": "demo", "license": "MIT"},
        "source": {"type": "none"},
        "depends": {"build": [], "runtime": []},
        "build": {"matrix": [{"platform": "linux", "arch": ["x86_64"], "script": "build.sh"}]},
        "package": {"files": ["bin/*"], **package_extra},
    }  # fmt: skip
    (d / "recipe.yaml").write_text(yaml.safe_dump(doc))
    return d


def test_recipe_baked_path_allow_parses_and_validates(tmp_path):
    entry = {"path": "share/doc/demo/*", "reason": "the build log, shipped as documentation"}
    d = _recipe_dir(tmp_path, {"baked_path_allow": [entry]})
    assert validation.validate_recipe_dir(d) == []
    assert Recipe.load(d).baked_path_allow == {"share/doc/demo/*": entry["reason"]}


def test_recipe_baked_path_allow_needs_a_reason(tmp_path):
    d = _recipe_dir(tmp_path, {"baked_path_allow": [{"path": "share/doc/*"}]})
    assert [e for e in validation.validate_recipe_dir(d) if ": package.baked_path_allow" in e]


def test_a_source_name_glued_to_the_next_literal_is_exempt(tmp_path):
    # Rust literals carry no NUL: a panic location runs into the next string.
    rodata = f"{WORK}/cargo/registry/src/pep508_rs-0.9.2/src/lib.rsregex parse error".encode()
    _write(tmp_path, "bin/maturin", _elf([(".rodata", ALLOC, rodata)]))
    assert bp.audit_tree(tmp_path, DIRS).ok


def test_a_one_letter_suffix_is_not_taken_for_a_glued_source_name(tmp_path):
    # "loaders.cache" starts with ".c": it is a file the library opens.
    path = f"{INSTALL}/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache"
    _write(tmp_path, "lib/libgdk_pixbuf-2.0.so.0", _elf([(".rodata", ALLOC, _s(path))]))
    assert [h.token for h in bp.audit_tree(tmp_path, DIRS).hits] == [path]


def test_cuda_device_code_is_exempt(tmp_path):
    _write(
        tmp_path, "lib/libggml-cuda.so", _elf([(".nv_fatbin", ALLOC, _s(f"{WORK}/src/ggml/mmq"))])
    )
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok and r.exempt["CUDA device code"] == 1


def _wasm(sections: list[tuple[int, bytes]]) -> bytes:
    def leb(n: int) -> bytes:
        out = b""
        while True:
            b = n & 0x7F
            n >>= 7
            out += bytes([b | (0x80 if n else 0)])
            if not n:
                return out

    return b"\0asm\x01\0\0\0" + b"".join(bytes([i]) + leb(len(d)) + d for i, d in sections)


def test_wasm_custom_sections_are_exempt_and_data_counts(tmp_path):
    name = b".debug_str"
    custom = bytes([len(name)]) + name + _s(f"{WORK}/build/lib/clang/23/include")
    _write(tmp_path, "cache/libbullet.o", _wasm([(0, custom)]))
    assert bp.audit_tree(tmp_path, DIRS).ok
    _write(tmp_path, "cache/libdata.o", _wasm([(0, custom), (11, _s(f"{INSTALL}/share/demo"))]))
    r = bp.audit_tree(tmp_path, DIRS)
    assert [(h.rel, h.where) for h in r.hits] == [("cache/libdata.o", "wasm section 11")]


def test_documentation_and_packlists_are_harmless(tmp_path):
    _write(tmp_path, "share/man/man5/krb5.conf.5", f"default: {INSTALL}/etc/krb5.conf\n")
    _write(tmp_path, "share/doc/demo/MODULES.txt", f"{INSTALL}/bin/demo\n")
    _write(tmp_path, "lib/perl5/5.40.2/x86_64-linux/.packlist", f"{INSTALL}/bin/cpan\n")
    _write(
        tmp_path, "bin/demo.pdb", b"Microsoft C/C++ MSF 7.00\r\n\x1a" + _s(f"{WORK}/build/demo.obj")
    )
    r = bp.audit_tree(tmp_path, DIRS)
    assert r.ok and sorted(r.allowed) == ["*.pdb", "*/.packlist", "share/doc/*", "share/man/*"]
