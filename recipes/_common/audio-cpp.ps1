# recipes/_common/audio-cpp.ps1 — the Windows (MSVC) build shared by
# recipes/audio-cpp and recipes/audio-cpp-cuda.  Same configuration and
# layout as audio-cpp.sh beside it, which explains them: the programs, ggml's
# DLLs and backend modules (one CPU module per instruction-set level, and for
# the CUDA build ggml-cuda.dll) and espeak-ng-data.bin go into
# libexec\audio-cpp; bin\ holds .cmd shims.
#
#   . "$scriptDir\..\_common\env-windows.ps1"
#   . "$scriptDir\..\_common\audio-cpp.ps1"
#   Invoke-AudioCppBuild -Variant cpu|cuda -RecipeDir $scriptDir

$script:AcppEspeakUrl = 'https://codeload.github.com/espeak-ng/espeak-ng/tar.gz/refs/tags/1.52.0'
$script:AcppEspeakSha256 = 'bb4338102ff3b49a81423da8a1a158b420124b055b60fa76cfb4b18677130a23'
$script:AcppPrograms = @('audiocpp_cli', 'audiocpp_server', 'audiocpp_gguf')

function Get-AcppSha256([string]$Path) {
    (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

# eSpeak-ng's source, where audio.cpp's ExternalProject looks for it; with the
# hash matching its URL_HASH it skips the download (see audio-cpp.sh).
function Invoke-AcppPrefetchEspeak {
    $dir = Join-Path $env:CVC_BUILD_DIR '_deps\espeak-static\download'
    $file = Join-Path $dir 'espeak-ng-1.52.0.tar.gz'
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    if (-not (Test-Path -LiteralPath $file) -or (Get-AcppSha256 $file) -ne $script:AcppEspeakSha256) {
        Write-Host "audio-cpp: downloading $($script:AcppEspeakUrl)"
        $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
        & $curl -fL --retry 5 --retry-delay 10 --retry-all-errors --connect-timeout 30 -o "$file.part" $script:AcppEspeakUrl
        if ($LASTEXITCODE -ne 0) { throw "audio-cpp: downloading eSpeak-ng failed" }
        Move-Item -Force -LiteralPath "$file.part" -Destination $file
    }
    $actual = Get-AcppSha256 $file
    if ($actual -ne $script:AcppEspeakSha256) {
        throw "audio-cpp: espeak-ng-1.52.0.tar.gz: SHA-256 mismatch: expected $($script:AcppEspeakSha256), got $actual"
    }
}

function Invoke-AudioCppBuild {
    param(
        [ValidateSet('cpu', 'cuda')][string]$Variant = 'cpu',
        [Parameter(Mandatory)][string]$RecipeDir
    )
    $recipeName = Split-Path -Leaf $RecipeDir
    $version = (Get-Content -LiteralPath (Join-Path $RecipeDir 'recipe.yaml') |
        Where-Object { $_ -match '^\s*upstream_version:' } | Select-Object -First 1) -replace '^\s*upstream_version:\s*"?([^"\s]+)"?.*$', '$1'

    Invoke-AcppPrefetchEspeak

    # Release always (see audio-cpp.sh); /MD, the runtime eSpeak's
    # ExternalProject build uses too.  ENGINE_ENABLE_LLAMAFILE=OFF as in
    # upstream's portable (all CPU variants) Windows release.
    $cmakeArgs = @(
        '-G', 'Ninja',
        '-S', $env:CVC_SOURCE_DIR,
        '-B', $env:CVC_BUILD_DIR,
        '-DCMAKE_BUILD_TYPE=Release',
        '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreadedDLL',
        '-DCMAKE_POLICY_VERSION_MINIMUM=3.5',
        '-DCMAKE_C_COMPILER=cl',
        '-DCMAKE_CXX_COMPILER=cl',
        "-DAUDIOCPP_VERSION=$version",
        '-DAUDIOCPP_DEPLOYMENT_BUILD=ON',
        '-DAUDIOCPP_BUILD_NATIVE_MODEL_MANAGER=OFF',
        '-DAUDIOCPP_BUILD_C_API=OFF',
        '-DAUDIOCPP_STATIC_ESPEAK=ON',
        '-DENGINE_BUILD_TESTS=OFF',
        '-DENGINE_ENABLE_NATIVE_CPU=OFF',
        '-DENGINE_ENABLE_CPU_ALL_VARIANTS=ON',
        '-DENGINE_ENABLE_OPENMP=OFF',
        '-DGGML_OPENMP=OFF',
        '-DGGML_CCACHE=OFF',
        '-DENGINE_ENABLE_VULKAN=OFF',
        '-DENGINE_ENABLE_METAL=OFF',
        '-DENGINE_ENABLE_LLAMAFILE=OFF'
    )

    if ($Variant -eq 'cuda') {
        if (-not $env:CVC_DEPS_PREFIX) { throw 'CVC_DEPS_PREFIX must be set' }
        $cuda = Join-Path $env:CVC_DEPS_PREFIX 'cuda'
        $nvcc = Join-Path $cuda 'bin\nvcc.exe'
        if (-not (Test-Path -LiteralPath $nvcc)) { throw "audio-cpp: no nvcc at $nvcc (cuda-toolkit build dependency)" }
        if (-not (Test-Path -LiteralPath (Join-Path $cuda 'include\cublas_v2.h'))) {
            throw "audio-cpp: no cuBLAS headers under $cuda\include (cuda-cublas build dependency)"
        }
        if (-not (Test-Path -LiteralPath (Join-Path $cuda 'lib\x64\cufft.lib'))) {
            throw "audio-cpp: no cufft.lib under $cuda\lib\x64 (cuda-cufft build dependency)"
        }
        $env:CUDA_PATH = $cuda
        $cmakeArgs += @(
            '-DENGINE_ENABLE_CUDA=ON',
            '-DENGINE_ENABLE_CUDA_GRAPHS=ON',
            '-DGGML_CUDA_NCCL=OFF',
            "-DCUDAToolkit_ROOT=$($cuda -replace '\\', '/')",
            "-DCMAKE_CUDA_COMPILER=$($nvcc -replace '\\', '/')"
        )
    } else {
        $cmakeArgs += @('-DENGINE_ENABLE_CUDA=OFF')
    }

    # As Invoke-CvcCMakeBuild: keep MSYS2's MinGW headers away from cl.exe.
    $origPath = $env:PATH
    $env:PATH = ($env:PATH -split ';' |
        Where-Object { $_ -notmatch '(?i)\\msys64\\' -and $_ -notmatch '(?i)\\msys32\\' }) -join ';'
    try {
        & cmake @cmakeArgs
        if ($LASTEXITCODE -ne 0) { throw 'audio-cpp: cmake configure failed' }
        # Only the programs (upstream's release targets), not every demo.
        $log = Join-Path $env:CVC_BUILD_DIR 'build.log'
        $buildArgs = @('--build', $env:CVC_BUILD_DIR, '-j', $env:CVC_JOBS, '--target') + $script:AcppPrograms
        & cmake @buildArgs *> $log
        if ($LASTEXITCODE -ne 0) {
            Get-Content -LiteralPath $log -Tail 150
            Write-Host '---- error lines ----'
            Select-String -LiteralPath $log -Pattern 'error|FAILED' | Select-Object -Last 40 | ForEach-Object { $_.Line }
            throw "audio-cpp: build failed (full log: $log)"
        }
        Get-Content -LiteralPath $log -Tail 5
    } finally {
        $env:PATH = $origPath
    }

    # Stage: libexec\audio-cpp, bin\ shims, licences, the test sample.
    $src = Join-Path $env:CVC_BUILD_DIR 'bin'
    $dest = Join-Path $env:CVC_INSTALL_DIR 'libexec\audio-cpp'
    $bin = Join-Path $env:CVC_INSTALL_DIR 'bin'
    New-Item -ItemType Directory -Force -Path $dest, $bin | Out-Null
    foreach ($p in $script:AcppPrograms) {
        $exe = Join-Path $src "$p.exe"
        if (-not (Test-Path -LiteralPath $exe)) { throw "audio-cpp: $exe was not built" }
        Copy-Item -LiteralPath $exe -Destination $dest -Force
        # cuBLAS (audio-cpp-cuda) is in the prefix's bin\; the programs' own
        # DLLs beside them win over anything there (Windows looks in the
        # program's directory first).
        $shim = "@setlocal`r`n@set `"PATH=%~dp0;%PATH%`"`r`n@`"%~dp0..\libexec\audio-cpp\$p.exe`" %*`r`n"
        [System.IO.File]::WriteAllText((Join-Path $bin "$p.cmd"), $shim)
    }
    $data = Join-Path $src 'espeak-ng-data.bin'
    if (-not (Test-Path -LiteralPath $data)) { throw "audio-cpp: $data was not built" }
    Copy-Item -LiteralPath $data -Destination $dest -Force
    Get-ChildItem -LiteralPath $src -Filter '*.dll' | Copy-Item -Destination $dest -Force

    # Licences and the sample: the same files as acpp_stage in audio-cpp.sh.
    $lic = Join-Path $env:CVC_INSTALL_DIR "share\licenses\$recipeName"
    $third = Join-Path $lic 'third-party'
    New-Item -ItemType Directory -Force -Path $third | Out-Null
    Copy-Item -LiteralPath (Join-Path $env:CVC_SOURCE_DIR 'LICENSE') -Destination (Join-Path $lic 'LICENSE') -Force
    $copying = Join-Path $src 'licenses\espeak-ng\COPYING'
    if (-not (Test-Path -LiteralPath $copying)) { throw "audio-cpp: $copying missing (static eSpeak-ng not staged?)" }
    Copy-Item -LiteralPath $copying -Destination (Join-Path $third 'espeak-ng-COPYING') -Force
    foreach ($d in @('ggml', 'cJSON', 'cpp-httplib', 'libyaml', 'llama_tokenizer', 'lz4', 'sentencepiece', 'utf8proc')) {
        foreach ($f in @('LICENSE', 'LICENSE.md', 'LICENSE.txt', 'License.md', 'COPYING')) {
            $cand = Join-Path $env:CVC_SOURCE_DIR "external\$d\$f"
            if (Test-Path -LiteralPath $cand) {
                Copy-Item -LiteralPath $cand -Destination (Join-Path $third "$d-$f") -Force
                break
            }
        }
    }
    $readme = @"
audio.cpp (https://github.com/0xShug0/audio.cpp) is Apache-2.0 (LICENSE).

The programs in libexec/audio-cpp link eSpeak-ng 1.52.0 statically
(https://github.com/espeak-ng/espeak-ng), which is GPL-3.0-or-later
(third-party/espeak-ng-COPYING); the programs are therefore distributed under
GPL-3.0-or-later as a whole.  espeak-ng-data.bin is eSpeak-ng's data, under
the same licence.  The corresponding source is audio.cpp's and eSpeak-ng's
release tarballs named in cvcpkg's audio-cpp recipe, with the recipe's
patches.

Also built in, each under its own licence (third-party/): ggml (MIT), cJSON
(MIT), cpp-httplib (MIT), libyaml (MIT), lz4 (BSD-2-Clause), sentencepiece
(Apache-2.0), utf8proc (MIT).  external/llama_tokenizer (unicode.cpp,
unicode-data.cpp, bpe-core.cpp) is tokenizer code from llama.cpp and carries
no licence file of its own; llama.cpp is MIT, by the ggml authors, the same
terms as third-party/ggml-LICENSE.

"@
    [System.IO.File]::WriteAllText((Join-Path $lic 'README'), $readme.Replace("`r`n", "`n"))

    $samples = Join-Path $env:CVC_INSTALL_DIR 'share\audio-cpp\samples'
    New-Item -ItemType Directory -Force -Path $samples | Out-Null
    foreach ($ext in @('wav', 'txt')) {
        Copy-Item -LiteralPath (Join-Path $env:CVC_SOURCE_DIR "assets\asr_validation\librispeech\librispeech_test_clean_6930-75918-0000.$ext") -Destination $samples -Force
    }
    $sampleReadme = @"
librispeech_test_clean_6930-75918-0000.wav (16 kHz mono) and .txt (its
transcript): utterance 6930-75918-0000 of LibriSpeech test-clean (OpenSLR
SLR12, https://www.openslr.org/12), by Vassil Panayotov, Guoguo Chen, Daniel
Povey and Sanjeev Khudanpur, from LibriVox recordings.  Licence: Creative
Commons Attribution 4.0 International
(https://creativecommons.org/licenses/by/4.0/).  Copied unchanged from
audio.cpp's ASR validation assets (assets/asr_validation/librispeech).
The audio-cpp-model-* tests use it as the reference voice for voice cloning.

"@
    [System.IO.File]::WriteAllText((Join-Path $samples 'README'), $sampleReadme.Replace("`r`n", "`n"))
}
