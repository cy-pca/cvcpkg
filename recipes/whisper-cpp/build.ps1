# recipes/whisper-cpp/build.ps1 — build whisper.cpp (and the ggml copy in its
# source tree) on Windows with MSVC.  Same configuration as build.sh, which
# explains the options: the shared build loads the best CPU backend module
# (bin\ggml-cpu-<level>.dll) at run time; the static build links one portable
# CPU backend.
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. "$scriptDir\..\_common\env-windows.ps1"

$cmakeArgs = @(
    '-DWHISPER_BUILD_TESTS=OFF',
    '-DWHISPER_BUILD_EXAMPLES=ON',
    '-DWHISPER_BUILD_SERVER=ON',
    '-DWHISPER_SDL2=OFF',
    '-DWHISPER_CURL=OFF',
    '-DWHISPER_FATAL_WARNINGS=OFF',
    '-DGGML_NATIVE=OFF',
    '-DGGML_OPENMP=OFF',
    '-DGGML_CCACHE=OFF',
    '-DGGML_BUILD_TESTS=OFF',
    '-DGGML_BUILD_EXAMPLES=OFF'
)

if ($env:CVC_LINK -eq 'static') {
    $cmakeArgs += @(
        '-DGGML_BACKEND_DL=OFF',
        '-DGGML_CPU_ALL_VARIANTS=OFF',
        '-DGGML_AVX=OFF', '-DGGML_AVX2=OFF', '-DGGML_AVX_VNNI=OFF',
        '-DGGML_FMA=OFF', '-DGGML_F16C=OFF', '-DGGML_BMI2=OFF',
        '-DGGML_AVX512=OFF'
    )
} else {
    $cmakeArgs += @(
        '-DGGML_BACKEND_DL=ON',
        '-DGGML_CPU_ALL_VARIANTS=ON'
    )
}

Invoke-CvcCMakeBuild $cmakeArgs

# Upstream's test recording, for smoke tests and the model packages' tests.
$samples = Join-Path $env:CVC_INSTALL_DIR 'share\whisper-cpp\samples'
New-Item -ItemType Directory -Force -Path $samples | Out-Null
Copy-Item (Join-Path $env:CVC_SOURCE_DIR 'samples\jfk.wav') (Join-Path $samples 'jfk.wav') -Force
