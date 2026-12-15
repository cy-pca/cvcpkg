# recipes/whisper-cpp/build.ps1 — build whisper.cpp (and the ggml copy in its
# source tree) with the CPU backends on Windows with MSVC.  The configuration,
# shared with whisper-cpp-cuda, is in recipes/_common/whisper-cpp.ps1, and why
# in recipes/_common/whisper-cpp.sh.
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. "$scriptDir\..\_common\env-windows.ps1"
. "$scriptDir\..\_common\whisper-cpp.ps1"

Invoke-WhisperCppBuild -Variant cpu
