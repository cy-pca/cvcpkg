"""recipes/firefox-esr: recipe.yaml, release.lock and scripts/firefox_esr_lock.py agree.

The build scripts trust release.lock; recipe.yaml documents the release and the
sha256 of the signed SHA256SUMS the lock was cut from.  A bump that updates one
and not the others would build one release while the package claims another.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

_REPO = Path(__file__).resolve().parents[2]
_RECIPE_DIR = _REPO / "recipes" / "firefox-esr"
_SCRIPT = _REPO / "scripts" / "firefox_esr_lock.py"


def _load():
    spec = importlib.util.spec_from_file_location("firefox_esr_lock", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


mod = _load()


def _lock() -> tuple[str, str, dict[str, tuple[str, str]]]:
    release = sums = ""
    entries: dict[str, tuple[str, str]] = {}
    for line in (_RECIPE_DIR / "release.lock").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        key, rest = line.split(" ", 1)
        if key == "release":
            release = rest
        elif key == "sha256sums":
            sums = rest
        else:
            sha, path = rest.split(" ", 1)
            entries[key] = (sha, path)
    return release, sums, entries


def _recipe() -> dict:
    return yaml.safe_load((_RECIPE_DIR / "recipe.yaml").read_text(encoding="utf-8"))


def test_lock_lists_every_platform_the_script_knows():
    release, sums, entries = _lock()
    assert re.fullmatch(r"\d+\.\d+(\.\d+)?esr", release)
    assert re.fullmatch(r"[0-9a-f]{64}", sums)
    assert set(entries) == set(mod.ARCHIVES)
    for plat, (sha, path) in entries.items():
        assert re.fullmatch(r"[0-9a-f]{64}", sha), plat
        assert path == mod.ARCHIVES[plat].format(v=release), plat


def test_recipe_documents_the_locked_release():
    release, sums, _ = _lock()
    data = _recipe()
    assert data["recipe"]["upstream_version"] == release.removesuffix("esr")
    assert data["redistributable"] is False
    src = data["source"]
    assert src["base_url"].rstrip("/").endswith("/" + release)
    assert src["artifacts"], "source.artifacts lists the platforms covered"
    for plat, art in src["artifacts"].items():
        assert art["url"] == f"{mod.BASE_URL}/{release}/SHA256SUMS", plat
        assert art["sha256"] == sums, plat


def test_parse_sums_and_render_lock():
    v = "153.9.0esr"
    paths = [p.format(v=v) for p in mod.ARCHIVES.values()]
    text = "".join(f"{i:064x}  {p}\n" for i, p in enumerate(paths, 1))
    text += f"{0:064x}  linux-x86_64/de/firefox-{v}.tar.xz\n"
    sums = mod.parse_sums(text)
    assert sums[paths[0]] == f"{1:064x}"
    lock = mod.render_lock(v, "ab" * 32, "SUBKEY", sums)
    assert f"release {v}\n" in lock
    assert f"sha256sums {'ab' * 32}\n" in lock
    # Paths with spaces (the macOS and Windows archives) stay whole.
    assert f"windows-x86_64 {4:064x} win64/en-US/Firefox Setup {v}.exe\n" in lock
    assert "/de/" not in lock


def test_render_lock_refuses_a_missing_archive():
    with pytest.raises(SystemExit, match="not in"):
        mod.render_lock("153.9.0esr", "ab" * 32, "SUBKEY", {})
