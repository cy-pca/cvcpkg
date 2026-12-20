#!/usr/bin/env pwsh
#Requires -Version 5.1
# recipes/cuda-cufft/build.ps1 — lay out NVIDIA cuFFT from NVIDIA's own
# redist archive on Windows.
#
# Runs under pwsh 7 or Windows PowerShell 5.1, like cuda-cublas/build.ps1:
# it runs on every machine that installs audio-cpp-cuda (cuFFT is its runtime
# dependency and is never published), and a stock Windows has only 5.1.
#
# Same contract as recipes/cuda-cublas: `redistributable: false`, so this
# runs only on the machine installing the recipe; the archive comes from
# developer.download.nvidia.com and is checked against redist.lock before it
# is unpacked; NVIDIA's files are copied, never edited.
#
# Layout (beside cuda-toolkit's tree, which find_package(CUDAToolkit) reads):
#
#   cuda\include\cufft.h, cufftXt.h, cudalibxt.h
#   cuda\lib\x64\cufft.lib            import library (CUDA::cufft)
#   bin\cufft64_11.dll                runtime, beside the prefix's programs
#   share\licenses\cuda-cufft\EULA.txt
#
# cuFFTW (the FFTW3 interface: cufftw.h, cufftw.lib, cufftw64_11.dll) is
# left out; nothing in cvcpkg uses it.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $env:CVC_INSTALL_DIR) { throw 'CVC_INSTALL_DIR must be set' }
if (-not $env:CVC_BUILD_DIR)   { throw 'CVC_BUILD_DIR must be set' }

$lock = Join-Path $PSScriptRoot 'redist.lock'
$base = 'https://developer.download.nvidia.com/compute/cuda/redist'
$key  = 'windows-x86_64'
if ($env:PROCESSOR_ARCHITECTURE -and $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw "cuda-cufft: no NVIDIA redist entries for $($env:PROCESSOR_ARCHITECTURE) in redist.lock"
}

$rows = @(Get-Content -LiteralPath $lock |
    Where-Object { $_ -and -not $_.StartsWith('#') -and $_.StartsWith("$key ") })
if ($rows.Count -ne 1) { throw "cuda-cufft: expected one $key line in redist.lock, found $($rows.Count)" }
$cols = $rows[0] -split '\s+', 6
$comp, $ver, $sha, $path = $cols[1], $cols[2], $cols[3], $cols[4]
if ($comp -ne 'libcufft') { throw "cuda-cufft: redist.lock names $comp, not libcufft" }
$file = Split-Path -Leaf $path

# Cache downloads by sha256 where cvcpkg keeps its own source cache
# (CVCPKG_SOURCE_CACHE_DIR; set it empty to disable), as cuda-toolkit does.
if (Test-Path Env:CVCPKG_SOURCE_CACHE_DIR) {
    $cache = $env:CVCPKG_SOURCE_CACHE_DIR
} elseif ($env:XDG_CACHE_HOME) {
    $cache = Join-Path $env:XDG_CACHE_HOME 'cvcpkg/sources'
} else {
    $cache = Join-Path $HOME '.cache/cvcpkg/sources'
}

# Invoke-WebRequest's own retries skip a connection reset before any
# response, so the loop is here (see cuda-toolkit/build.ps1).
$fetchAttempts = 5
function Get-Download([string]$uri, [string]$outFile) {
    for ($attempt = 1; $attempt -le $fetchAttempts; $attempt++) {
        try {
            Invoke-WebRequest -Uri $uri -OutFile $outFile -UseBasicParsing
            return
        } catch {
            if ($attempt -eq $fetchAttempts) {
                throw "cuda-cufft: download failed after $fetchAttempts attempts: ${uri}: $($_.Exception.Message)"
            }
            Write-Host "cuda-cufft: download failed (attempt $attempt of $fetchAttempts): $($_.Exception.Message); retrying in $($attempt * 5) s"
            Start-Sleep -Seconds ($attempt * 5)
        }
    }
}

$archive = if ($cache) { Join-Path $cache "$sha.zip" } else { '' }
if ($archive -and (Test-Path -LiteralPath $archive) -and
    (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -eq $sha) {
    Write-Host "cuda-cufft: $comp $ver (cached)"
} else {
    $archive = Join-Path $env:CVC_BUILD_DIR $file
    Write-Host "cuda-cufft: downloading $base/$path"
    # Invoke-WebRequest's progress bar slows a 0.2 GiB download to a crawl.
    $ProgressPreference = 'SilentlyContinue'
    Get-Download "$base/$path" $archive
    $actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $sha) { throw "cuda-cufft: sha256 mismatch for ${file}: expected $sha, got $actual" }
    if ($cache) {
        New-Item -ItemType Directory -Force -Path $cache | Out-Null
        Copy-Item -LiteralPath $archive -Destination (Join-Path $cache "$sha.zip") -Force
    }
}

$extract = Join-Path $env:CVC_BUILD_DIR 'redist'
if (Test-Path -LiteralPath $extract) { Remove-Item -LiteralPath $extract -Recurse -Force }
New-Item -ItemType Directory -Force -Path $extract | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($archive, $extract)
$top = Join-Path $extract ([IO.Path]::GetFileNameWithoutExtension($file))
if (-not (Test-Path -LiteralPath $top)) { throw "cuda-cufft: $file did not unpack to $(Split-Path -Leaf $top)\" }

$root = Join-Path $env:CVC_INSTALL_DIR 'cuda'
$inc  = Join-Path $root 'include'
$lib  = Join-Path $root 'lib\x64'
$bin  = Join-Path $env:CVC_INSTALL_DIR 'bin'
$lic  = Join-Path $env:CVC_INSTALL_DIR 'share\licenses\cuda-cufft'
New-Item -ItemType Directory -Force -Path $inc, $lib, $bin, $lic | Out-Null

foreach ($entry in Get-ChildItem -LiteralPath $top) {
    switch ($entry.Name) {
        'include' {
            foreach ($h in 'cufft.h', 'cufftXt.h', 'cudalibxt.h') {
                Copy-Item -LiteralPath (Join-Path $entry.FullName $h) -Destination $inc
            }
        }
        'lib' {
            Copy-Item -LiteralPath (Join-Path $entry.FullName 'x64\cufft.lib') -Destination $lib
        }
        'bin' {
            Get-ChildItem -LiteralPath $entry.FullName -File -Filter 'cufft64_*.dll' |
                Copy-Item -Destination $bin
        }
        'LICENSE' { Copy-Item -LiteralPath $entry.FullName -Destination (Join-Path $lic 'EULA.txt') }
        default { throw "cuda-cufft: unexpected $($entry.Name) in $file; teach build.ps1 where it goes" }
    }
}

foreach ($f in 'cuda/include/cufft.h', 'cuda/include/cufftXt.h', 'cuda/include/cudalibxt.h',
               'cuda/lib/x64/cufft.lib', 'bin/cufft64_11.dll',
               'share/licenses/cuda-cufft/EULA.txt') {
    if (-not (Test-Path -LiteralPath (Join-Path $env:CVC_INSTALL_DIR $f))) {
        throw "cuda-cufft: $f missing from the staged tree"
    }
}
Write-Host "cuda-cufft: cuFFT $ver staged under $env:CVC_INSTALL_DIR"
