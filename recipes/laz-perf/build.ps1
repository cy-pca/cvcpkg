# recipes/laz-perf/build.ps1 — build laz-perf on Windows via CMake + MSVC.
# The shared library exports its API with __declspec through LAZPERF_EXPORT
# (lazperf_base.hpp), which upstream's CMake sets for the library.
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. "$scriptDir\..\_common\env-windows.ps1"

Invoke-CvcCMakeBuild @(
    '-DWITH_TESTS=OFF'
)
