#!/usr/bin/env bash
# recipes/python314/build.sh — build CPython 3.14.11.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

export PYTHON_VERSION="3.14.11"
export PYTHON_MINOR="3.14"
source "${SCRIPT_DIR}/../_common/build-python.sh"

# The stdlib extension modules that need a cvcpkg dependency.  configure leaves
# out a module whose library it does not find, and make install succeeds
# without it, so a missing one shows up only at import (decimal falls back to
# _pydecimal silently).  _zstd (compression.zstd) is new in 3.14 and needs
# libzstd; the rest are python313's.  -I: nothing of the build environment.
"${CVC_INSTALL_DIR}/bin/python3.14" -I -c '
import importlib, sys
mods = ["_ssl", "_hashlib", "_sqlite3", "_ctypes", "_lzma", "_bz2", "zlib",
        "readline", "_curses", "_decimal", "_zstd"]
missing = []
for m in mods:
    try:
        importlib.import_module(m)
    except ImportError as e:
        missing.append("%s (%s)" % (m, e))
if missing:
    sys.exit("python314: stdlib modules missing: " + "; ".join(missing))
import ssl, sqlite3, zlib, compression.zstd as zstd
assert zstd.decompress(zstd.compress(b"x" * 100)) == b"x" * 100
print("python314: stdlib check OK; %s, sqlite %s, zlib %s, zstd %s" % (
    ssl.OPENSSL_VERSION, sqlite3.sqlite_version, zlib.ZLIB_RUNTIME_VERSION,
    ".".join(map(str, zstd.zstd_version_info))))
'
