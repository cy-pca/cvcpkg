"""Archive writers stream to disk and still write the same bytes.

``create_archive`` used to build the whole uncompressed tar in a BytesIO and
compress it in one call (zip: ``writestr`` of each whole file), so packing
needed about twice the payload in RAM and multi-GB noarch models killed small
builders.  The writers now stream.  The archive SHA-256 is the package's
identity, so these tests pin the new writers to the bytes the in-memory
writers produced, and check that peak memory no longer grows with file size.
"""

from __future__ import annotations

import bz2
import gzip
import hashlib
import io
import lzma
import os
import random
import tarfile
import tempfile
import tracemalloc
import uuid
import zipfile
from pathlib import Path

import pytest

from cvcpkg import builder
from cvcpkg.builder import create_archive

FORMATS = ("tar.gz", "tar.xz", "tar.bz2", "zip")


def _can_symlink() -> bool:
    """True when this process may create symlinks (Windows needs elevation or
    Developer Mode; CI runners have it, unprivileged dev boxes may not)."""
    probe = os.path.join(tempfile.gettempdir(), f"cvc-symlink-probe-{uuid.uuid4().hex}")
    try:
        os.symlink("probe-target", probe)
    except (OSError, NotImplementedError):
        return False
    os.unlink(probe)
    return True


CAN_SYMLINK = _can_symlink()


# ── The in-memory writers as they were before streaming (reference) ──────


def _old_tar_bytes(staging_dir: Path) -> bytes:
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w") as tf:
        for entry in sorted(staging_dir.rglob("*")):
            arcname = str(entry.relative_to(staging_dir))
            info = tf.gettarinfo(str(entry), arcname=arcname)
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            if info.isreg():
                with open(entry, "rb") as fobj:
                    tf.addfile(info, fobj)
            else:
                tf.addfile(info)
    return tar_buf.getvalue()


def _old_tar_gz(staging_dir: Path, output: Path) -> None:
    raw = _old_tar_bytes(staging_dir)
    with open(output, "wb") as f_out:
        with gzip.GzipFile(fileobj=f_out, mode="wb", mtime=0) as gz:
            gz.write(raw)


def _old_tar_xz(staging_dir: Path, output: Path) -> None:
    output.write_bytes(lzma.compress(_old_tar_bytes(staging_dir)))


def _old_tar_bz2(staging_dir: Path, output: Path) -> None:
    output.write_bytes(bz2.compress(_old_tar_bytes(staging_dir)))


def _old_zip(staging_dir: Path, output: Path) -> None:
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for entry in sorted(staging_dir.rglob("*")):
            if entry.is_file():
                arcname = str(entry.relative_to(staging_dir))
                info = zipfile.ZipInfo(arcname, date_time=(2000, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(entry, "rb") as f:
                    zf.writestr(info, f.read())


_OLD_WRITERS = {
    "tar.gz": _old_tar_gz,
    "tar.xz": _old_tar_xz,
    "tar.bz2": _old_tar_bz2,
    "zip": _old_zip,
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── Staging tree ─────────────────────────────────────────────────────────


@pytest.fixture
def staging(tmp_path: Path) -> Path:
    """Files, nested subdirs, an empty dir, an empty file and a symlink.

    ``share/model.bin`` is 2.5 MiB, half random and half repetitive, so it
    spans several copy-buffer reads (1 MiB) and several bzip2 blocks (900 kB):
    the boundaries where a streaming writer could diverge from one-shot output.
    """
    root = tmp_path / "staging"
    (root / "bin").mkdir(parents=True)
    (root / "lib" / "pkgconfig").mkdir(parents=True)
    (root / "share" / "doc" / "deep" / "er").mkdir(parents=True)
    (root / "share" / "empty-dir").mkdir(parents=True)

    rng = random.Random(677)
    (root / "share" / "model.bin").write_bytes(
        rng.randbytes(1280 * 1024) + b"ggml weights " * (1280 * 1024 // 13)
    )
    (root / "bin" / "tool").write_bytes(b"#!/bin/sh\necho tool\n")
    (root / "lib" / "libfoo.so.1").write_bytes(rng.randbytes(70_001))
    (root / "lib" / "pkgconfig" / "foo.pc").write_text("Name: foo\nVersion: 1.0\n")
    (root / "share" / "doc" / "deep" / "er" / "README").write_text("nested\n" * 100)
    (root / "share" / "doc" / "EMPTY").write_bytes(b"")
    if CAN_SYMLINK:
        os.symlink("libfoo.so.1", root / "lib" / "libfoo.so")
    return root


# ── Byte identity ────────────────────────────────────────────────────────


@pytest.mark.parametrize("fmt", FORMATS)
def test_streaming_writer_matches_in_memory_writer(staging: Path, tmp_path: Path, fmt) -> None:
    new_dir = tmp_path / "new"
    archive, sha, size = create_archive(
        staging, new_dir, "foo", "1.0+cvc.1", "any", "noarch", "none", "none", fmt=fmt
    )
    # Same basename on both sides: the gzip header records the output's name.
    old = tmp_path / "old" / archive.name
    old.parent.mkdir()
    _OLD_WRITERS[fmt](staging, old)

    assert sha == _sha256(archive)
    assert size == archive.stat().st_size
    assert sha == _sha256(old), f"{fmt}: streaming writer changed the archive bytes"
    assert archive.read_bytes() == old.read_bytes()


def test_tree_covers_symlink_empty_file_and_dirs(staging: Path, tmp_path: Path) -> None:
    """The fixture exercises every member type the tar writer handles."""
    archive, _sha, _size = create_archive(
        staging, tmp_path / "out", "foo", "1.0", "linux", "x86_64", "release", "shared"
    )
    with tarfile.open(archive) as tf:
        members = {m.name.replace("\\", "/"): m for m in tf.getmembers()}
    assert members["share/doc/EMPTY"].isreg() and members["share/doc/EMPTY"].size == 0
    assert members["share/empty-dir"].isdir()
    assert members["share/doc/deep/er"].isdir()
    assert members["share/model.bin"].size == (staging / "share" / "model.bin").stat().st_size
    if CAN_SYMLINK:
        assert members["lib/libfoo.so"].issym()
        assert members["lib/libfoo.so"].linkname == "libfoo.so.1"
    assert all(m.mtime == 0 and m.uid == 0 and m.gid == 0 for m in members.values())
    assert all(m.uname == "" and m.gname == "" for m in members.values())


def test_tar_member_order_is_sorted_rglob(staging: Path, tmp_path: Path) -> None:
    archive, _sha, _size = create_archive(
        staging, tmp_path / "out", "foo", "1.0", "linux", "x86_64", "release", "shared"
    )
    with tarfile.open(archive) as tf:
        names = tf.getnames()
    expected = [p.relative_to(staging).as_posix() for p in sorted(staging.rglob("*"))]
    assert names == expected


def test_reproducible_across_runs(staging: Path, tmp_path: Path) -> None:
    for fmt in FORMATS:
        a = create_archive(
            staging, tmp_path / "a", "foo", "1.0", "any", "noarch", "none", "none", fmt=fmt
        )
        b = create_archive(
            staging, tmp_path / "b", "foo", "1.0", "any", "noarch", "none", "none", fmt=fmt
        )
        assert a[1] == b[1], fmt


# ── Memory ───────────────────────────────────────────────────────────────


def _peak_traced(fmt: str, staging: Path, out: Path) -> int:
    writer = {
        "tar.gz": builder._archive_tar_gz,
        "tar.xz": builder._archive_tar_xz,
        "tar.bz2": builder._archive_tar_bz2,
        "zip": builder._archive_zip,
    }[fmt]
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        base, _ = tracemalloc.get_traced_memory()
        writer(staging, out)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return peak - base


@pytest.mark.parametrize("fmt", FORMATS)
def test_packing_memory_does_not_grow_with_file_size(tmp_path: Path, fmt) -> None:
    """A 32 MiB file packs in about the memory a 1 KiB file does.

    The in-memory writers needed at least the payload (32 MiB here); the
    streaming ones hold one copy buffer plus the compressor's fixed state, which
    the small-file run measures and the comparison subtracts (xz's encoder alone
    is ~90 MiB at preset 6).
    """
    small = tmp_path / "small"
    small.mkdir()
    (small / "f.bin").write_bytes(b"x" * 1024)
    big = tmp_path / "big"
    big.mkdir()
    big_size = 32 * 1024 * 1024
    with open(big / "f.bin", "wb") as f:
        chunk = b"\0" * (1024 * 1024)
        for _ in range(big_size // len(chunk)):
            f.write(chunk)

    small_peak = _peak_traced(fmt, small, tmp_path / f"small.{fmt}")
    big_peak = _peak_traced(fmt, big, tmp_path / f"big.{fmt}")
    assert big_peak - small_peak < 8 * 1024 * 1024, (
        f"{fmt}: packing a {big_size >> 20} MiB file peaked {big_peak >> 20} MiB "
        f"(1 KiB file: {small_peak >> 20} MiB); the writer is buffering the payload"
    )
