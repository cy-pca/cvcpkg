#!/usr/bin/env python3
"""recipes/_common/compile_pyc.py -- checked-hash .pyc for a Python column's staged site-packages.

Usage, under the column's own target interpreter:

    <prefix>/bin/python3.X -I compile_pyc.py <install dir> <site-packages>

A column installs its wheel with ``pip install --no-compile``, so pip writes no bytecode. But the
build script then imports the package from the staged tree to check it (cvc_python_check,
Invoke-CvcPythonCheck, or a hand-written script's own check), and that import writes __pycache__
into it: timestamp .pyc, at optimization level 0 only, for just the modules the check touched, each
recording the builder's job directory as its source path. A bundle unpacks every file with mtime 0
(builder._write_deterministic_tar), so not one of those .pyc matched its source once installed.
rich-cp314 15.0.0+cvc.1 shipped 42 of them for its 100 modules, and kti-ops' cp314 closure took
1.7 s to import from a read-only prefix, every run, instead of 0.5 s.

This script:

1. removes every __pycache__ under <site-packages> (pip wrote none, so the build's imports wrote
   them all);
2. compiles every module at optimization levels 0, 1 and 2 to checked-hash .pyc, which record a
   hash of the source rather than its mtime, so they stay valid wherever the prefix is unpacked,
   moved or mounted read-only. Each records its source path relative to <install dir>
   (lib/python3.X/site-packages/..., or Lib/site-packages/... on Windows), as
   _common/build-python.sh does for the stdlib;
3. fails if any .pyc is not checked-hash, records an absolute path, or is missing for a module
   that compiles. A module this interpreter cannot compile (Python 2 syntax, a template) is left
   without .pyc and listed: importing it fails anyway, so nothing is lost.

It uses the standard library only and runs on every interpreter cvcpkg ships (3.11 to 3.14t).
"""

from __future__ import annotations

import compileall
import importlib.util
import marshal
import os
import py_compile
import shutil
import sys
import warnings

#: The optimization levels compiled, as make install does for the stdlib: -O and -OO runs find
#: their .pyc too.
LEVELS = (0, 1, 2)
#: The header flags of a checked-hash .pyc (PEP 552): bit 0 hash-based, bit 1 check_source.
CHECKED_HASH = 0b11


def _drop_pycache(site: str) -> int:
    removed = 0
    for dirpath, dirnames, _ in os.walk(site):
        if "__pycache__" in dirnames:
            shutil.rmtree(os.path.join(dirpath, "__pycache__"))
            dirnames.remove("__pycache__")
            removed += 1
    return removed


def _compiles(path: str) -> bool:
    with open(path, "rb") as f:
        source = f.read()
    try:
        compile(source, path, "exec", dont_inherit=True)
    except (SyntaxError, ValueError):  # ValueError: null bytes (3.11), undecodable source
        return False
    return True


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: compile_pyc.py <install dir> <site-packages>", file=sys.stderr)
        return 2
    # Both resolved the same way, so the install dir is a prefix of every path compileall builds
    # (macOS' /tmp is /private/tmp) and -s strips it.
    install_dir, site = (os.path.realpath(a) for a in argv[1:3])
    if not os.path.isdir(site):
        print(f"compile_pyc.py: no site-packages at {site}", file=sys.stderr)
        return 1
    rel_site = os.path.relpath(site, install_dir)

    dropped = _drop_pycache(site)
    # SyntaxWarnings (invalid escape sequences) are the package's business, not this build's.
    warnings.simplefilter("ignore")
    compileall.compile_dir(
        site,
        quiet=1,
        force=True,
        optimize=list(LEVELS),
        invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
        stripdir=install_dir,
    )

    n_py, n_pyc = 0, 0
    timestamped, absolute, missing, uncompilable = [], [], [], []
    for dirpath, _, names in os.walk(site):
        for name in names:
            path = os.path.join(dirpath, name)
            if name.endswith(".pyc"):
                n_pyc += 1
                with open(path, "rb") as f:
                    data = f.read()
                if int.from_bytes(data[4:8], "little") != CHECKED_HASH:
                    timestamped.append(path)
                elif os.path.isabs(marshal.loads(data[16:]).co_filename):
                    absolute.append(path)
            elif name.endswith(".py"):
                n_py += 1
                cached = [
                    importlib.util.cache_from_source(path, optimization="" if lvl == 0 else lvl)
                    for lvl in LEVELS
                ]
                if not all(os.path.isfile(c) for c in cached):
                    (missing if _compiles(path) else uncompilable).append(path)

    print(
        f"compile_pyc.py: {rel_site}: {n_py} .py, {n_pyc} .pyc at -O levels 0-2 "
        f"({dropped} __pycache__ from the build's imports replaced); "
        f"{len(timestamped)} not checked-hash, {len(absolute)} with an absolute source path, "
        f"{len(missing)} missing"
    )
    if uncompilable:
        print(
            f"compile_pyc.py: {len(uncompilable)} .py this interpreter cannot compile, "
            "left without .pyc:"
        )
        for path in uncompilable[:10]:
            print(f"  {os.path.relpath(path, site)}")
    bad = timestamped + absolute + missing
    for path in bad[:10]:
        print(f"  {os.path.relpath(path, site)}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
