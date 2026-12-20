# recipes/_common/whisper-cpp.ps1 — the Windows (MSVC) build shared by
# recipes/whisper-cpp and recipes/whisper-cpp-cuda.  Same configuration as
# whisper-cpp.sh beside it, which explains the options: the shared build loads
# the best CPU backend module (bin\ggml-cpu-<level>.dll) and, for the CUDA
# build, bin\ggml-cuda.dll at run time; the static build links one portable
# CPU backend.
#
#   . "$scriptDir\..\_common\env-windows.ps1"
#   . "$scriptDir\..\_common\whisper-cpp.ps1"
#   Invoke-WhisperCppBuild -Variant cpu|cuda

function Invoke-WhisperCppBuild {
    param([ValidateSet('cpu', 'cuda')][string]$Variant = 'cpu')

    $cmakeArgs = @(
        '-DWHISPER_BUILD_TESTS=OFF',
        '-DWHISPER_BUILD_EXAMPLES=ON',
        '-DWHISPER_BUILD_SERVER=ON',
        '-DWHISPER_SDL2=ON',
        '-DWHISPER_CURL=OFF',
        '-DWHISPER_FATAL_WARNINGS=OFF',
        '-DGGML_NATIVE=OFF',
        '-DGGML_OPENMP=OFF',
        '-DGGML_CCACHE=OFF',
        '-DGGML_BUILD_TESTS=OFF',
        '-DGGML_BUILD_EXAMPLES=OFF'
    )

    if ($env:CVC_LINK -eq 'static') {
        if ($Variant -eq 'cuda') { throw 'whisper-cpp: the CUDA build needs CVC_LINK=shared (GGML_BACKEND_DL)' }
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

    if ($Variant -eq 'cuda') {
        # cuda-toolkit and cuda-cublas (build dependencies) lay the toolkit out
        # under <deps prefix>\cuda.  Name it explicitly so a system toolkit on
        # the builder (CUDA_PATH) is never picked up instead.
        if (-not $env:CVC_DEPS_PREFIX) { throw 'CVC_DEPS_PREFIX must be set' }
        $cuda = Join-Path $env:CVC_DEPS_PREFIX 'cuda'
        $nvcc = Join-Path $cuda 'bin\nvcc.exe'
        if (-not (Test-Path -LiteralPath $nvcc)) { throw "whisper-cpp: no nvcc at $nvcc (cuda-toolkit build dependency)" }
        if (-not (Test-Path -LiteralPath (Join-Path $cuda 'include\cublas_v2.h'))) {
            throw "whisper-cpp: no cuBLAS headers under $cuda\include (cuda-cublas build dependency)"
        }
        $env:CUDA_PATH = $cuda
        # ggml's default architecture list for CUDA 12.9 (see whisper-cpp.sh).
        $cmakeArgs += @(
            '-DGGML_CUDA=ON',
            '-DGGML_CUDA_NCCL=OFF',
            "-DCUDAToolkit_ROOT=$($cuda -replace '\\', '/')",
            "-DCMAKE_CUDA_COMPILER=$($nvcc -replace '\\', '/')"
        )
    }

    Invoke-CvcCMakeBuild $cmakeArgs

    # Upstream's test recording, for smoke tests and the model packages' tests.
    $samples = Join-Path $env:CVC_INSTALL_DIR 'share\whisper-cpp\samples'
    New-Item -ItemType Directory -Force -Path $samples | Out-Null
    Copy-Item (Join-Path $env:CVC_SOURCE_DIR 'samples\jfk.wav') (Join-Path $samples 'jfk.wav') -Force
}
