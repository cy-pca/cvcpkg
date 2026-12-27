#!/usr/bin/env pwsh
# recipes/python314/build.ps1 — build CPython 3.14 on Windows (MSVC).
#
# The whole build is _common/build-python.ps1: PCbuild against the cvcpkg
# openssl/zlib/bzip2/xz/sqlite/libffi/zstd deps, nothing downloaded, then
# PC\layout into a python.org-style tree at the prefix root (python.exe,
# python314.dll, Lib\, DLLs\, include\, libs\).
#
# 3.14's PCbuild compiles zlib-ng into python314.dll and zstd into _zstd; both
# take cvcpkg's builds instead (zlib, linked in as for 3.13, and zstd.dll; see
# _common/python-externals.targets).
#
# -NoPythonForBuild: as for 3.13, the source tarball ships the code
# generators' outputs, so no Python goes into this build.
$ErrorActionPreference = 'Stop'
$SCRIPT_DIR = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $SCRIPT_DIR "../_common/build-python.ps1")

Invoke-CvcPythonBuild -NoPythonForBuild
