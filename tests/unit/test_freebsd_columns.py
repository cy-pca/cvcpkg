"""FreeBSD columns: freebsd (14.x) and freebsd15 as separate catalog keys.

A FreeBSD 14.x binary links libutil.so.9, which 15.x replaced with libutil.so.10,
so it does not start there; a 15.x one does not start on 14.x.  These tests pin
the pieces that keep the columns apart: host detection, the recipe family
fallback, and the pack-time check of each object's FreeBSD ABI tag.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest
import yaml

from cvcpkg import freebsd
from cvcpkg import platform as plat
from cvcpkg.builder import Recipe, RecipeError, _entry_applies_to, _select_matrix_entry

# ── synthetic ELF objects ──────────────────────────────────────────


def _note(name: bytes, ntype: int, desc: bytes, endian: str) -> bytes:
    def pad(b: bytes) -> bytes:
        return b + b"\0" * (-len(b) % 4)

    return struct.pack(endian + "III", len(name), len(desc), ntype) + pad(name) + pad(desc)


def _elf(version: int | None, *, bits: int = 64, endian: str = "<", segments: bool = True) -> bytes:
    """A minimal ELF holding one note (a FreeBSD ABI tag, unless *version* is None).

    With *segments* the note is a PT_NOTE program header (an executable or
    shared object); without, an SHT_NOTE section (no program headers).
    """
    if version is None:
        note = _note(b"GNU\0", 3, b"\0" * 16, endian)
    else:
        note = _note(b"FreeBSD\0", 1, struct.pack(endian + "I", version), endian)
    ident = b"\x7fELF" + bytes([2 if bits == 64 else 1, 1 if endian == "<" else 2, 1]) + b"\0" * 9
    if bits == 64:
        ehsize, phentsize, shentsize = 64, 56, 64
        note_off = ehsize + (phentsize if segments else shentsize)
        if segments:
            hdr = struct.pack(
                endian + "HHIQQQIHHHHHH",
                3,
                62,
                1,
                0,
                ehsize,
                0,
                0,
                ehsize,
                phentsize,
                1,
                shentsize,
                0,
                0,
            )
            table = struct.pack(endian + "IIQQQQQQ", 4, 4, note_off, 0, 0, len(note), len(note), 4)
        else:
            hdr = struct.pack(
                endian + "HHIQQQIHHHHHH",
                1,
                62,
                1,
                0,
                0,
                ehsize,
                0,
                ehsize,
                phentsize,
                0,
                shentsize,
                1,
                0,
            )
            table = struct.pack(endian + "IIQQQQIIQQ", 0, 7, 0, 0, note_off, len(note), 0, 0, 4, 0)
    else:
        ehsize, phentsize, shentsize = 52, 32, 40
        note_off = ehsize + (phentsize if segments else shentsize)
        if segments:
            hdr = struct.pack(
                endian + "HHIIIIIHHHHHH",
                3,
                3,
                1,
                0,
                ehsize,
                0,
                0,
                ehsize,
                phentsize,
                1,
                shentsize,
                0,
                0,
            )
            table = struct.pack(endian + "IIIIIIII", 4, note_off, 0, 0, len(note), len(note), 4, 4)
        else:
            hdr = struct.pack(
                endian + "HHIIIIIHHHHHH",
                1,
                3,
                1,
                0,
                0,
                ehsize,
                0,
                ehsize,
                phentsize,
                0,
                shentsize,
                1,
                0,
            )
            table = struct.pack(endian + "IIIIIIIIII", 0, 7, 0, 0, note_off, len(note), 0, 0, 4, 0)
    return ident + hdr + table + note


# ── abi_version ────────────────────────────────────────────────────


@pytest.mark.parametrize("bits", [64, 32])
@pytest.mark.parametrize("endian", ["<", ">"])
@pytest.mark.parametrize("segments", [True, False])
def test_abi_version_reads_the_freebsd_tag(bits, endian, segments):
    assert (
        freebsd.abi_version(_elf(1501000, bits=bits, endian=endian, segments=segments)) == 1501000
    )


@pytest.mark.parametrize(
    "data",
    [
        _elf(None),  # a note, but not FreeBSD's
        b"#!/bin/sh\n" * 10,
        b"\x7fELF" + b"\0" * 60,  # ELF magic, no class
        _elf(1404000)[:70],  # truncated before its note
    ],
)
def test_abi_version_is_none_without_a_freebsd_tag(data):
    assert freebsd.abi_version(data) is None


# ── check_column ───────────────────────────────────────────────────


def _tree(tmp_path: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return tmp_path


def test_freebsd15_takes_only_15x_objects(tmp_path):
    root = _tree(
        tmp_path / "a", {"bin/python3.13": _elf(1501000), "lib/libpython3.13.so.1.0": _elf(1501000)}
    )
    (root / "lib/libpython3.13.so").symlink_to("libpython3.13.so.1.0")
    majors = freebsd.built_majors(root)  # the symlink is skipped, its target counted once
    assert {m: sorted(f) for m, f in majors.items()} == {
        15: ["bin/python3.13", "lib/libpython3.13.so.1.0"]
    }
    ok, msg = freebsd.check_column(root, "freebsd15")
    assert ok, msg
    ok, msg = freebsd.check_column(root, "freebsd")
    assert not ok
    assert "built on 15.x" in msg and "FreeBSD 14.x or older" in msg


def test_a_14x_object_is_refused_in_freebsd15(tmp_path):
    root = _tree(tmp_path, {"bin/python3.13": _elf(1404000), "lib/x.so": _elf(1501000)})
    ok, msg = freebsd.check_column(root, "freebsd15")
    assert not ok
    assert "bin/python3.13 built on 14.x" in msg
    assert "Build it on a FreeBSD 15.x builder" in msg


def test_the_legacy_column_takes_14x_and_older(tmp_path):
    root = _tree(tmp_path, {"a": _elf(1404000), "b": _elf(1302000), "c": b"plain data"})
    assert freebsd.check_column(root, "freebsd")[0]


def test_a_tree_without_freebsd_objects_passes(tmp_path):
    root = _tree(tmp_path, {"lib/python3.13/x.py": b"print(1)\n", "lib/linux.so": _elf(None)})
    assert freebsd.check_column(root, "freebsd15") == (True, "no FreeBSD-built ELF objects")
    assert freebsd.check_column(root, "linux")[0]


# ── the platform vocabulary ────────────────────────────────────────


def test_freebsd15_is_canonical_and_in_the_family():
    assert "freebsd15" in plat.CANONICAL_PLATFORMS
    assert plat.platform_family("freebsd15") == "freebsd"
    assert plat.platform_family("freebsd") == "freebsd"
    assert plat.platform_family("linux") == "linux"
    assert plat.platform_in("freebsd15", ["freebsd"])
    assert plat.platform_in("freebsd15", ["freebsd15"])
    assert not plat.platform_in("freebsd", ["freebsd15"])
    assert not plat.platform_in("openbsd", ["freebsd"])


@pytest.mark.parametrize(
    ("major", "column"),
    [(13, "freebsd"), (14, "freebsd"), (15, "freebsd15"), (16, "freebsd16")],
)
def test_freebsd_column(major, column):
    assert plat.freebsd_column(major) == column


def test_a_major_with_no_column_is_not_canonical():
    assert plat.freebsd_column(16) not in plat.CANONICAL_PLATFORMS


@pytest.mark.parametrize(
    ("platform", "major"),
    [("freebsd", 14), ("freebsd15", 15), ("linux", None), ("freebsd16", None)],
)
def test_freebsd_column_major(platform, major):
    assert plat.freebsd_column_major(platform) == major


@pytest.mark.parametrize(("value", "major"), [("15", 15), ("15.1", 15), ("14.4-RELEASE", 14)])
def test_host_freebsd_major_override(monkeypatch, value, major):
    monkeypatch.setenv("CVCPKG_HOST_FREEBSD", value)
    assert plat.host_freebsd_major() == major


def test_host_freebsd_major_reads_the_userland(monkeypatch):
    monkeypatch.delenv("CVCPKG_HOST_FREEBSD", raising=False)
    monkeypatch.setattr(plat, "_command_output", lambda argv: "15.1-RELEASE-p1\n")
    monkeypatch.setattr(plat.platform, "release", lambda: "14.4-RELEASE")
    assert plat.host_freebsd_major() == 15


def test_host_freebsd_major_falls_back_to_a_freebsd_kernel(monkeypatch):
    monkeypatch.delenv("CVCPKG_HOST_FREEBSD", raising=False)
    monkeypatch.setattr(plat, "_command_output", lambda argv: None)
    monkeypatch.setattr(plat.platform, "system", lambda: "FreeBSD")
    monkeypatch.setattr(plat.platform, "release", lambda: "15.1-RELEASE-p1")
    assert plat.host_freebsd_major() == 15
    monkeypatch.setattr(plat.platform, "release", lambda: "unknown")
    assert plat.host_freebsd_major() == 14


@pytest.mark.parametrize(
    ("system", "release"), [("Darwin", "25.2.0"), ("Linux", "6.8.0-90-generic")]
)
def test_another_kernels_release_says_nothing(monkeypatch, system, release):
    """A test that sets sys.platform to freebsd* runs on macOS or Linux: their releases
    (Darwin 25, Linux 6) must not be read as a FreeBSD major."""
    monkeypatch.delenv("CVCPKG_HOST_FREEBSD", raising=False)
    monkeypatch.setattr(plat, "_command_output", lambda argv: None)
    monkeypatch.setattr(plat.platform, "system", lambda: system)
    monkeypatch.setattr(plat.platform, "release", lambda: release)
    assert plat.host_freebsd_major() == 14
    monkeypatch.setattr(sys, "platform", "freebsd13")
    assert plat.detect_platform() == "freebsd"


@pytest.mark.parametrize(("value", "detected"), [("14.4", "freebsd"), ("15.1", "freebsd15")])
def test_a_freebsd_host_detects_its_column(monkeypatch, value, detected):
    monkeypatch.setattr(sys, "platform", "freebsd15")
    monkeypatch.setenv("CVCPKG_HOST_FREEBSD", value)
    assert plat.detect_platform() == detected
    assert plat.detect_libc() == "freebsd-libc"


def test_dragonfly_stays_on_the_legacy_column(monkeypatch):
    monkeypatch.setattr(sys, "platform", "dragonfly6")
    monkeypatch.setenv("CVCPKG_HOST_FREEBSD", "15")
    assert plat.detect_platform() == "freebsd"


def test_a_freebsd_entry_is_not_the_any_fallback_for_freebsd15():
    assert not plat.served_by_any_entry(["freebsd", "any"], "freebsd15")
    assert plat.served_by_any_entry(["windows", "any"], "freebsd15")


# ── recipes: the family fallback ──────────────────────────────────


def _recipe(tmp_path: Path, matrix: list[dict]) -> Recipe:
    d = tmp_path / "recipes" / "testpkg"
    d.mkdir(parents=True)
    (d / "recipe.yaml").write_text(
        yaml.dump(
            {
                "schema_version": 1,
                "recipe": {"name": "testpkg", "upstream_version": "1.0.0", "cvc_revision": 1},
                "source": {"type": "vendored", "path": "third-party/testpkg"},
                "patches": [],
                "build": {"matrix": matrix},
                "package": {"files": ["lib/*"], "cmake_packages": []},
            }
        )
    )
    return Recipe.load(d)


def test_freebsd15_builds_with_the_freebsd_entry(tmp_path):
    r = _recipe(
        tmp_path,
        [
            {"platform": "linux", "script": "build.sh"},
            {"platform": "freebsd", "script": "build-bsd.sh"},
            {"platform": "any", "script": "build-any.sh"},
        ],
    )
    assert _select_matrix_entry(r, "freebsd15").script == "build-bsd.sh"
    assert _select_matrix_entry(r, "freebsd").script == "build-bsd.sh"


def test_a_freebsd15_entry_of_its_own_wins(tmp_path):
    r = _recipe(
        tmp_path,
        [
            {"platform": "freebsd", "script": "build-14.sh"},
            {"platform": "freebsd15", "script": "build-15.sh"},
        ],
    )
    assert _select_matrix_entry(r, "freebsd15").script == "build-15.sh"
    assert _select_matrix_entry(r, "freebsd").script == "build-14.sh"


def test_freebsd15_without_a_freebsd_entry(tmp_path):
    r = _recipe(tmp_path, [{"platform": "any", "script": "build.sh"}])
    assert _select_matrix_entry(r, "freebsd15").script == "build.sh"
    r = _recipe(tmp_path / "b", [{"platform": "linux", "script": "build.sh"}])
    with pytest.raises(RecipeError, match="platform 'freebsd15'"):
        _select_matrix_entry(r, "freebsd15")


def test_a_freebsd_scoped_package_file_applies_to_freebsd15():
    entry = {"glob": "lib/libfoo.so*", "platforms": ["freebsd"]}
    assert _entry_applies_to(entry, "freebsd15")
    assert not _entry_applies_to({"glob": "lib/x.so", "platforms": ["linux"]}, "freebsd15")
    assert _entry_applies_to("lib/libfoo.so*", "freebsd15")
    assert not _entry_applies_to("bin/foo.dll", "freebsd15")


# ── the fleet builder: implicit tools ─────────────────────────────


@pytest.mark.parametrize(
    ("platform", "host", "link", "recipe", "tools"),
    [
        (
            "freebsd15",
            "",
            "shared",
            "openssl",
            ("patchelf",),
        ),  # the first freebsd15 populate missed it
        ("freebsd", "", "shared", "openssl", ("patchelf",)),
        ("linux", "", "shared", "openssl", ("patchelf",)),
        ("openbsd", "", "shared", "openssl", ()),
        ("freebsd15", "", "static", "openssl", ()),
        ("freebsd15", "", "shared", "patchelf", ()),
        ("windows", "linux", "shared", "openssl", ()),
    ],
)
def test_a_job_installs_cvcpkgs_own_patchelf(platform, host, link, recipe, tools):
    from cvcpkg.cli._builder import _implicit_tools

    assert _implicit_tools(platform, host, link, recipe) == tools


def test_a_freebsd15_job_takes_its_freebsd_scoped_deps():
    """cmake's freebsd15 job built against the host's libcurl 8.24 (whose CURLPROXY_* are
    long now) because its curl runtime dep, scoped `platforms: [..., freebsd, ...]`, was
    dropped by an exact-match filter. The job's dep filters go by family."""
    from cvcpkg.cli._builder import _dep_version_specs, _host_tool_names

    depends = {
        "runtime": [
            {"name": "curl", "version": ">=8.0", "platforms": ["linux", "freebsd"]},
            {"name": "openssl", "version": "^3.0"},
        ],
        "build": [{"name": "libffi", "version": ">=3", "platforms": ["freebsd"]}],
        "host_tools": [
            {"name": "patchelf", "platforms": ["linux", "freebsd"]},
            {"name": "nasm", "platforms": ["windows"]},
            "cmake",
        ],
    }
    assert _dep_version_specs(depends, "freebsd15") == {
        "curl": [">=8.0"],
        "openssl": ["^3.0"],
        "libffi": [">=3"],
    }
    assert _host_tool_names(depends, "freebsd15") == ["patchelf", "cmake"]
    assert _host_tool_names(depends, "openbsd") == ["cmake"]
