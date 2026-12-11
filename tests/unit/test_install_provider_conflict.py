"""`cvcpkg install` and a provider picked for a name the prefix already fills.

Found on 2026-12-11 on a CUDA host (prettyhatemachine).  A prefix held the CPU
``libcvc`` 4.0.14+cvc.2; ``cvcpkg install arisrvx==4.0.14+cvc.1`` then
resolved arisrvx's ``libcvc ==4.0.14`` to the provider ``libcvc-cuda``
4.0.14+cvc.1 (``provides: [libcvc]``, ``requires_capabilities: [cuda]``, and
the resolver ranks capability providers first).  It installed it over the CPU
package with exit 0, and the lockfile listed both:

* the conflict check keyed the picks by the name the resolver needed
  (``libcvc``), so the installed ``libcvc`` was taken for the bundle being
  installed and never compared with ``libcvc-cuda``;
* the resolver never looked at the prefix, so a dependency on a name the
  prefix already filled still went to the highest-ranked provider;
* the progress line said "installing libcvc 4.0.14+cvc.1" for the
  libcvc-cuda bundle;
* the stale-catalog WARNING counted only top-level requests as constrained, so
  the 4.0.14 that arisrvx's own ``==4.0.14`` held back from 4.0.15 printed
  "No version was requested ... this should not happen".
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import yaml

from cvcpkg.cli import main
from cvcpkg.lockfile import LockEntry, Lockfile
from cvcpkg.manifest import CatalogEntry, ComponentReq, Dependency
from cvcpkg.resolver import resolve


def _row(name, version, *, deps=(), provides=(), caps=()):
    return {
        "name": name,
        "version": version,
        "upstream_version": version.split("+")[0],
        "platform": "linux",
        "arch": "x86_64",
        "build_type": "release",
        "link": "shared",
        "sha256": f"{name}-{version}",
        "size_bytes": 1,
        "archive_url": "",
        "source_release": "",
        "required_deps": [{"name": n, "version": v} for n, v in deps],
        "provides": list(provides),
        "requires_capabilities": list(caps),
    }


def _catalog(tmp_path: Path, *, cpu_4015=True) -> Path:
    """The live catalog's shape: both libcvc variants list `provides: [libcvc]`."""
    rows = [
        _row("libcvc", "4.0.14+cvc.2", provides=["libcvc"]),
        _row("libcvc-cuda", "4.0.14+cvc.1", provides=["libcvc"], caps=["cuda"]),
        _row("libcvc-cuda", "4.0.15+cvc.1", provides=["libcvc"], caps=["cuda"]),
        _row("arisrvx", "4.0.14+cvc.1", deps=[("libcvc", "==4.0.14")]),
        _row("arisrvx", "4.0.15+cvc.1", deps=[("libcvc", "==4.0.15")]),
        _row("zlib", "1.3.0+cvc.1"),
        _row("zlib", "1.3.1+cvc.1", deps=[("arisrvx", "==4.0.15")]),
    ]
    if cpu_4015:
        rows.append(_row("libcvc", "4.0.15+cvc.1", provides=["libcvc"]))
    p = tmp_path / "catalog.yaml"
    p.write_text(yaml.safe_dump({"schema_version": 1, "revision": 1, "bundles": rows}))
    return p


def _seed(prefix: Path, bundles: dict[str, str]) -> Path:
    """Record *bundles* ({name: version}) as installed; return the lockfile."""
    lock_path = prefix / "share" / "libcvc-deps" / "lockfile.yaml"
    Lockfile(
        platform="linux",
        arch="x86_64",
        config="release",
        link="shared",
        bundles=[LockEntry(name=n, version=v) for n, v in bundles.items()],
    ).write(lock_path)
    return lock_path


def _install(tmp_path, cat, *components):
    """`cvcpkg install` into tmp_path/prefix with downloads mocked; return
    (exit code, {bundle name: version} passed to install_entry)."""
    with mock.patch("cvcpkg.installer.install_entry") as inst:
        ret = main(
            [
                "install",
                *components,
                "--catalog",
                str(cat),
                "--prefix",
                str(tmp_path / "prefix"),
                "--platform",
                "linux",
                "--arch",
                "x86_64",
            ]
        )
    return ret, {c.args[0].name: c.args[0].version for c in inst.call_args_list}


def _locked(lock_path: Path) -> dict[str, str]:
    return {b.name: b.version for b in Lockfile.read(lock_path).bundles}


# ── install: the prefix's own variant ───────────────────────────


def test_a_dependency_keeps_the_variant_already_in_the_prefix(tmp_path, monkeypatch, capsys):
    # The 2026-12-11 repro.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    lock = _seed(tmp_path / "prefix", {"libcvc": "4.0.14+cvc.2"})
    ret, got = _install(tmp_path, _catalog(tmp_path), "arisrvx==4.0.14+cvc.1")
    assert ret == 0
    assert got == {"arisrvx": "4.0.14+cvc.1", "libcvc": "4.0.14+cvc.2"}
    assert _locked(lock) == {"arisrvx": "4.0.14+cvc.1", "libcvc": "4.0.14+cvc.2"}
    out = capsys.readouterr().out
    assert "libcvc: using libcvc, already in the prefix, over libcvc-cuda" in out


def test_the_kept_variant_still_upgrades_in_place(tmp_path, monkeypatch):
    # Only the variant is kept; its newest fitting version is picked as before.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    lock = _seed(tmp_path / "prefix", {"libcvc": "4.0.14+cvc.2"})
    ret, got = _install(tmp_path, _catalog(tmp_path), "arisrvx==4.0.15+cvc.1")
    assert ret == 0
    assert got == {"arisrvx": "4.0.15+cvc.1", "libcvc": "4.0.15+cvc.1"}
    assert _locked(lock) == {"arisrvx": "4.0.15+cvc.1", "libcvc": "4.0.15+cvc.1"}


def test_a_provider_is_refused_over_the_package_it_would_replace(tmp_path, monkeypatch, capsys):
    # No CPU libcvc 4.0.15, so arisrvx 4.0.15 can only get libcvc-cuda, which
    # must not land beside the installed libcvc.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    lock = _seed(tmp_path / "prefix", {"libcvc": "4.0.14+cvc.2"})
    ret, got = _install(tmp_path, _catalog(tmp_path, cpu_4015=False), "arisrvx==4.0.15+cvc.1")
    assert ret != 0 and not got
    err = capsys.readouterr().err
    assert "'libcvc-cuda' conflicts with installed package 'libcvc'" in err
    assert "'libcvc-cuda' was picked to provide 'libcvc'" in err
    assert "cvcpkg uninstall libcvc" in err
    assert _locked(lock) == {"libcvc": "4.0.14+cvc.2"}


def test_a_fresh_prefix_still_gets_the_capability_provider(tmp_path, monkeypatch, capsys):
    # By design: nothing installed, so a CUDA host's libcvc is libcvc-cuda.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    ret, got = _install(tmp_path, _catalog(tmp_path), "arisrvx==4.0.14+cvc.1")
    assert ret == 0
    assert got == {"arisrvx": "4.0.14+cvc.1", "libcvc-cuda": "4.0.14+cvc.1"}
    out = capsys.readouterr()
    # The progress line names the bundle, not the name it was picked for.
    assert "installing libcvc-cuda 4.0.14+cvc.1 (for libcvc) ..." in out.out
    assert "installing libcvc 4.0.14+cvc.1" not in out.out
    # arisrvx's own `libcvc ==4.0.14` held it below 4.0.15: no stale-catalog alarm.
    assert "WARNING" not in out.err


def test_reinstalling_the_provider_over_itself_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    _seed(tmp_path / "prefix", {"libcvc-cuda": "4.0.14+cvc.1"})
    ret, got = _install(tmp_path, _catalog(tmp_path), "arisrvx==4.0.14+cvc.1")
    assert ret == 0
    assert got == {"arisrvx": "4.0.14+cvc.1", "libcvc-cuda": "4.0.14+cvc.1"}


def test_an_explicit_request_for_the_other_variant_is_refused(tmp_path, monkeypatch, capsys):
    # Switching variants takes an uninstall first; the error says so.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "cuda")
    _seed(tmp_path / "prefix", {"libcvc": "4.0.14+cvc.2"})
    ret, got = _install(tmp_path, _catalog(tmp_path), "libcvc-cuda")
    assert ret != 0 and not got
    assert "'libcvc-cuda' conflicts with installed package 'libcvc'" in capsys.readouterr().err


def test_the_stale_catalog_warning_still_fires_when_nothing_constrained_it(
    tmp_path, monkeypatch, capsys
):
    # zlib 1.3.1 needs arisrvx 4.0.15, and arisrvx 4.0.14 is pinned, so 1.3.0 is
    # picked although no version of zlib was requested or required: still worth
    # the warning, which is about revision selection, not dependency pins.
    monkeypatch.setenv("CVCPKG_CAPABILITIES", "")
    ret, got = _install(tmp_path, _catalog(tmp_path), "arisrvx==4.0.14+cvc.1", "zlib")
    assert ret == 0 and got["zlib"] == "1.3.0+cvc.1"
    err = capsys.readouterr().err
    assert "WARNING: resolved zlib == 1.3.0+cvc.1" in err
    assert "WARNING: resolved libcvc" not in err


# ── resolver: prefer ────────────────────────────────────────────


def _entry(name, version, *, provides=(), caps=(), deps=()):
    return CatalogEntry(
        name=name,
        version=version,
        upstream_version=version.split("+")[0],
        cvc_revision=int(version.rsplit(".", 1)[1]),
        platform="linux",
        arch="x86_64",
        build_type="release",
        link="shared",
        sha256="0" * 64,
        size_bytes=1,
        archive_url="",
        source_release="",
        required_deps=[Dependency(name=n, version=v) for n, v in deps],
        provides=list(provides),
        requires_capabilities=list(caps),
    )


def _candidates(*entries):
    out: dict[str, list[CatalogEntry]] = {}
    for e in entries:
        out.setdefault(e.name, []).append(e)
    return out


CPU_14 = _entry("libcvc", "4.0.14+cvc.2", provides=["libcvc"])
CPU_15 = _entry("libcvc", "4.0.15+cvc.1", provides=["libcvc"])
CUDA_15 = _entry("libcvc-cuda", "4.0.15+cvc.1", provides=["libcvc"], caps=["cuda"])
ROCM_15 = _entry("libcvc-rocm", "4.0.15+cvc.1", provides=["libcvc"], caps=["rocm"])


class TestPrefer:
    def test_without_it_the_capability_provider_wins(self):
        r = resolve(
            [ComponentReq(name="libcvc")], _candidates(CPU_15, CUDA_15), capabilities={"cuda"}
        )
        assert r.picked["libcvc"] is CUDA_15 and r.kept == {}

    def test_an_installed_variant_ranks_first(self):
        r = resolve(
            [ComponentReq(name="libcvc")],
            _candidates(CPU_15, CUDA_15),
            capabilities={"cuda"},
            prefer={"libcvc"},
        )
        assert r.picked["libcvc"] is CPU_15
        assert r.kept == {"libcvc": ["libcvc-cuda"]}

    def test_versions_keep_their_order_within_the_variant(self):
        r = resolve(
            [ComponentReq(name="libcvc")],
            _candidates(CPU_14, CPU_15, CUDA_15),
            capabilities={"cuda"},
            prefer={"libcvc"},
        )
        assert r.picked["libcvc"] is CPU_15

    def test_the_next_variant_is_picked_when_the_installed_one_does_not_fit(self):
        r = resolve(
            [ComponentReq(name="libcvc", version="==4.0.15")],
            _candidates(CPU_14, CUDA_15),
            capabilities={"cuda"},
            prefer={"libcvc"},
        )
        assert r.picked["libcvc"] is CUDA_15 and r.kept == {}

    def test_an_installed_provider_ranks_first_too(self):
        r = resolve(
            [ComponentReq(name="libcvc")],
            _candidates(CPU_15, CUDA_15, ROCM_15),
            capabilities={"cuda", "rocm"},
            prefer={"libcvc-rocm"},
        )
        assert r.picked["libcvc"] is ROCM_15
        assert r.kept == {"libcvc": ["libcvc-cuda"]}

    def test_a_name_with_one_variant_is_unaffected(self):
        old = _entry("zlib", "1.3.0+cvc.1")
        new = _entry("zlib", "1.3.1+cvc.1")
        r = resolve([ComponentReq(name="zlib")], _candidates(old, new), prefer={"zlib"})
        assert r.picked["zlib"] is new and r.kept == {}
