# recipes/audio-cpp-cuda/build.ps1 — build audio.cpp (and the ggml copy in its
# source tree, and eSpeak-ng linked in) with the CPU backends and the CUDA
# backend on Windows, with MSVC and nvcc.  The configuration, shared with
# audio-cpp, is in recipes/_common/audio-cpp.ps1, and why in
# recipes/_common/audio-cpp.sh.
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$recipeDir = $scriptDir
. "$scriptDir\..\_common\env-windows.ps1"
. "$recipeDir\..\_common\audio-cpp.ps1"

Invoke-AudioCppBuild -Variant cuda -RecipeDir $recipeDir
