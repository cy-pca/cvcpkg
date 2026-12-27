"""Python columns ship checked-hash .pyc (recipes/_common/compile_pyc.py).

A column installs its wheel with ``pip install --no-compile``, then imports the package from the
staged tree to check it, and that import writes timestamp .pyc into the bundle for just the modules
it touched. A bundle unpacks with mtime 0, so none of them matched once installed: kti-ops' cp314
closure took 1.7 s to import from a read-only prefix, every run, instead of 0.5 s. compile_pyc.py
replaces them with checked-hash .pyc for every module, and cvc_python_check and
Invoke-CvcPythonCheck end with it.
"""

from __future__ import annotations

import marshal
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

COMMON = Path(__file__).resolve().parents[2] / "recipes" / "_common"
RECIPES = COMMON.parent
TOOL = COMMON / "compile_pyc.py"
PYVER = f"{sys.version_info.major}.{sys.version_info.minor}"
LEVELS = ("", ".opt-1", ".opt-2")


def _stage(tmp_path: Path) -> tuple[Path, Path]:
    """A column's install dir: a package, a single module and a Python 2 file."""
    install = tmp_path / "install"
    site = install / "lib" / f"python{PYVER}" / "site-packages"
    pkg = site / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("from . import mod\n")
    (pkg / "mod.py").write_text('"""Docstring."""\nassert True\nVALUE = 1\n')
    (pkg / "py2only.py").write_text("print 'python 2'\n")
    (site / "single.py").write_text("X = 1\n")
    return install, site


def _import_as_the_check_does(site: Path, modules: str = "pkg, single") -> None:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    env["PYTHONPATH"] = str(site)
    subprocess.run([sys.executable, "-c", f"import {modules}"], env=env, check=True)


def _run(install: Path, site: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(TOOL), str(install), str(site)], capture_output=True, text=True
    )


def _pycs(source: Path) -> list[Path]:
    tag = sys.implementation.cache_tag
    return [source.parent / "__pycache__" / f"{source.stem}.{tag}{lvl}.pyc" for lvl in LEVELS]


def _flags(pyc: Path) -> int:
    return int.from_bytes(pyc.read_bytes()[4:8], "little")


def test_replaces_the_checks_timestamp_pyc_with_checked_hash(tmp_path):
    install, site = _stage(tmp_path)
    _import_as_the_check_does(site)
    assert _flags(_pycs(site / "pkg" / "mod.py")[0]) == 0  # what the check leaves behind

    result = _run(install, site)
    assert result.returncode == 0, result.stdout + result.stderr

    for source in (site / "pkg" / "__init__.py", site / "pkg" / "mod.py", site / "single.py"):
        for pyc in _pycs(source):
            assert _flags(pyc) == 0b11, pyc  # hash-based, checked
            # The source path relative to the prefix, not the builder's job directory.
            assert marshal.loads(pyc.read_bytes()[16:]).co_filename == os.path.relpath(
                source, install
            )
    assert not any(p.exists() for p in _pycs(site / "pkg" / "py2only.py"))
    assert "1 .py this interpreter cannot compile" in result.stdout
    assert "py2only.py" in result.stdout
    assert "4 .py, 9 .pyc" in result.stdout


def test_drops_pyc_whose_source_is_gone(tmp_path):
    install, site = _stage(tmp_path)
    (site / "pkg" / "gone.py").write_text("Y = 2\n")
    _import_as_the_check_does(site, "pkg.gone")
    (site / "pkg" / "gone.py").unlink()

    assert _run(install, site).returncode == 0
    assert not list((site / "pkg" / "__pycache__").glob("gone.*"))


@pytest.mark.skipif(sys.platform == "win32", reason="a read-only directory is POSIX permissions")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anyway")
def test_fails_when_a_module_that_compiles_gets_no_pyc(tmp_path):
    install, site = _stage(tmp_path)
    locked = site / "locked"
    locked.mkdir()
    (locked / "fine.py").write_text("Z = 3\n")
    locked.chmod(stat.S_IRUSR | stat.S_IXUSR)  # no room for __pycache__
    try:
        result = _run(install, site)
    finally:
        locked.chmod(stat.S_IRWXU)
    assert result.returncode == 1
    assert "1 missing" in result.stdout
    assert os.path.join("locked", "fine.py") in result.stderr


@pytest.mark.skipif(not shutil.which("bash") or sys.platform == "win32", reason="bash helper")
@pytest.mark.skipif(
    bool(sysconfig.get_config_var("Py_GIL_DISABLED")), reason="cvc_python_check wants a cpXY column"
)
def test_cvc_python_check_ends_by_compiling(tmp_path):
    install, site = _stage(tmp_path)
    deps_bin = tmp_path / "deps" / "bin"
    deps_bin.mkdir(parents=True)
    # cvc_python_exe resolves <deps>/bin/pythonX.Y; stand the test interpreter in for it.
    shim = deps_bin / f"python{PYVER}"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
    env.update(
        CVC_DEPS_PREFIX=str(tmp_path / "deps"),
        CVC_INSTALL_DIR=str(install),
        CVC_PYTHON_ABI=f"cp{PYVER.replace('.', '')}",
        CVC_PYTHON_INTERPRETER=f"python{PYVER.replace('.', '')}",
    )
    result = subprocess.run(
        ["bash", "-c", f'. "{COMMON / "python-wheel.sh"}"; cvc_python_check "import pkg, single"'],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "check OK" in result.stdout
    assert "compile_pyc.py:" in result.stdout
    assert all(_flags(p) == 0b11 for p in _pycs(site / "pkg" / "mod.py"))


@pytest.mark.skipif(not shutil.which("bash") or sys.platform == "win32", reason="bash helper")
@pytest.mark.parametrize("platform", ["wasm", "wasm-mt", "wasi", "cosmo"])
def test_cvc_python_compile_skips_interpreters_that_do_not_run_here(tmp_path, platform):
    result = subprocess.run(
        ["bash", "-c", f'. "{COMMON / "python-wheel.sh"}"; cvc_python_compile'],
        env={**os.environ, "CVC_INSTALL_DIR": str(tmp_path), "CVC_PLATFORM": platform},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "does not run here" in result.stdout


def test_python_wheel_ps1_check_ends_by_compiling():
    text = (COMMON / "python-wheel.ps1").read_text(encoding="utf-8")
    # Resolved at dot-source time, where $PSScriptRoot is _common.
    assert "$CvcCompilePycScript = Join-Path $PSScriptRoot 'compile_pyc.py'" in text
    check = text[text.index("function Invoke-CvcPythonCheck") :]
    body = check[: check.index("\n}\n")]
    assert body.rstrip().endswith("Invoke-CvcPythonCompile -SitePackages $libdir.FullName")


# Columns whose scripts neither call the shared check nor cvc_python_compile /
# Invoke-CvcPythonCompile themselves, so they still ship the check's timestamp .pyc.  Each needs
# the call after its own check, as cffi, cryptography, pyyaml, maturin, setuptools-rust and
# setuptools-scm have.  A recipe leaves this list when it gets one; nothing joins it.
_SH_PENDING = frozenset(
    """
    bcrypt-cp311 bcrypt-cp312 bcrypt-cp313 bcrypt-cp313t drjit-cp313 greenlet-cp311
    greenlet-cp312 greenlet-cp313 h5py-cp311 h5py-cp312 h5py-cp313 lupa-cp311 lupa-cp312
    lupa-cp313 lxml-cp311 lxml-cp312 lxml-cp313 markupsafe-cp311 markupsafe-cp312
    markupsafe-cp313 markupsafe-cp313t matplotlib-cp312 matplotlib-cp313 mitsuba-cp313
    numpy-cp311 numpy-cp312 numpy-cp313 numpy-cp313t nvidia-cublas-cu12-cp311
    nvidia-cuda-cupti-cu12-cp311 nvidia-cuda-nvrtc-cu12-cp311 nvidia-cuda-runtime-cu12-cp311
    nvidia-cudnn-cu12-cp311 nvidia-cufft-cu12-cp311 nvidia-cufile-cu12-cp311
    nvidia-curand-cu12-cp311 nvidia-cusolver-cu12-cp311 nvidia-cusparse-cu12-cp311
    nvidia-cusparselt-cu12-cp311 nvidia-nccl-cu12-cp311 nvidia-nvjitlink-cu12-cp311
    nvidia-nvtx-cu12-cp311 pillow-cp312 pillow-cp313 pydantic-core-cp311 pydantic-core-cp312
    pydantic-core-cp313 pymupdf-cp311 pymupdf-cp312 pymupdf-cp313 pyside6-cp311 pyside6-cp312
    pyside6-cp313 py-spy shiboken6-cp311 shiboken6-cp312 shiboken6-cp313 sionna-rt-cp313
    vtk-python-cp311 vtk-python-cp312 vtk-python-cp313
    """.split()
)
_PS1_PENDING = frozenset(
    """
    bcrypt-cp311 bcrypt-cp312 bcrypt-cp313 bcrypt-cp313t greenlet-cp311 greenlet-cp312
    greenlet-cp313 h5py-cp311 h5py-cp312 h5py-cp313 lupa-cp311 lupa-cp312 lupa-cp313 lxml-cp311
    lxml-cp312 lxml-cp313 markupsafe-cp311 markupsafe-cp312 markupsafe-cp313 markupsafe-cp313t
    nh3-cp311 nh3-cp312 nh3-cp313 numpy-cp311 numpy-cp312 numpy-cp313 orjson-cp311 orjson-cp312
    orjson-cp313 pydantic-core-cp311 pydantic-core-cp312 pydantic-core-cp313 pyside6-cp311
    py-spy scipy-cp312 shapely-cp312 shiboken6-cp311 vtk-python-cp311 vtk-python-cp312
    vtk-python-cp313
    """.split()
)
_PYTHON_BLOCK = re.compile(r"^python:", re.MULTILINE)


def _scripts_that_never_compile(script: str, calls: tuple[str, ...]) -> set[str]:
    found = set()
    for recipe in RECIPES.glob("*/recipe.yaml"):
        path = recipe.parent / script
        if not path.is_file() or not _PYTHON_BLOCK.search(recipe.read_text(encoding="utf-8")):
            continue
        if not any(c in path.read_text(encoding="utf-8") for c in calls):
            found.add(recipe.parent.name)
    return found


@pytest.mark.parametrize(
    "script, calls, pending",
    [
        ("build.sh", ("cvc_python_check", "cvc_python_compile"), _SH_PENDING),
        ("build.ps1", ("Invoke-CvcPythonCheck", "Invoke-CvcPythonCompile"), _PS1_PENDING),
    ],
)
def test_every_python_column_byte_compiles(script, calls, pending):
    never = _scripts_that_never_compile(script, calls)
    assert never - pending == set(), f"new columns whose {script} never byte-compiles"
    assert pending - never == set(), f"compile now; drop them from the {script} pending list"
