#Requires -Version 5.1
# recipes/ccache/build.ps1 — stage upstream's ccache release binary (windows).
#
# Runs under pwsh 7 or Windows PowerShell 5.1 (the #Requires line lets cvcpkg
# use 5.1 on a host without pwsh 7), so it sticks to cmdlets both have.
# Same as build.sh: download the release zip for this host, verify its pinned
# sha256 and install ccache.exe unchanged as bin\ccache.exe, with upstream's
# license files and a pointer to the source. Pure download, no compiler: like
# the other prebuilt recipes it does not source env-windows.ps1.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# Keep in step with build.sh and recipe.yaml's source.artifacts.
$ver = '4.14.4'
$base = "https://github.com/ccache/ccache/releases/download/v$ver"
# The source release: the license texts come from it (the Windows zip carries
# LICENSE.md, which names GPL-3.0.txt and LGPL-3.0.txt, but not those files).
$srcAsset = "ccache-$ver.tar.gz"
$srcSha = '8363eae5113ba3d11671fc71ef12f80bcd4c7fa68b5caf9a3ac184f8b9c03da1'

# An x64 PowerShell on an arm64 machine reports AMD64 in
# PROCESSOR_ARCHITECTURE and the real architecture in PROCESSOR_ARCHITEW6432.
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
switch ($arch) {
    'AMD64' {
        $stem = "ccache-$ver-windows-x86_64"
        $sha = 'e3084bd3660319dd27d561edb95e33a926b11ca1617985ea50ed8a2ec24fe80e'
    }
    'ARM64' {
        $stem = "ccache-$ver-windows-aarch64"
        $sha = 'e69a95ddc9772eb14dda60fd1e0cbb7b4b16f8a92f130654139f7f3edebc2b15'
    }
    default { throw "ccache: no Windows binary pinned for $arch" }
}
$asset = "$stem.zip"

function Get-Pinned([string]$Url, [string]$OutFile, [string]$Expected) {
    Write-Host "Downloading $Url ..."
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
    $got = (Get-FileHash $OutFile -Algorithm SHA256).Hash.ToLower()
    if ($got -ne $Expected) { throw "sha256 mismatch for ${Url}: expected $Expected, got $got" }
    Write-Host "sha256 OK ($got)"
}

$zip = Join-Path $env:CVC_BUILD_DIR $asset
$srcTar = Join-Path $env:CVC_BUILD_DIR $srcAsset
Get-Pinned "$base/$asset" $zip $sha
Get-Pinned "$base/$srcAsset" $srcTar $srcSha

$extract = Join-Path $env:CVC_BUILD_DIR 'extract'
$source = Join-Path $env:CVC_BUILD_DIR 'source'
foreach ($d in @($extract, $source)) {
    if (Test-Path $d) { Remove-Item -Recurse -Force $d }
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}
Expand-Archive -Path $zip -DestinationPath $extract -Force
# Windows' own bsdtar (Windows 10 1803 and later), not whatever tar is on PATH.
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
& $tar -x -z -f $srcTar -C $source --strip-components 1 "ccache-$ver/GPL-3.0.txt" "ccache-$ver/LGPL-3.0.txt"
if ($LASTEXITCODE -ne 0) { throw "tar could not extract the license texts from $srcAsset" }

$x = Join-Path $extract $stem
$exe = Join-Path $x 'ccache.exe'
$files = @($exe, (Join-Path $x 'LICENSE.md'), (Join-Path $source 'GPL-3.0.txt'), (Join-Path $source 'LGPL-3.0.txt'))
foreach ($f in $files) {
    if (-not (Test-Path $f)) { throw "no $(Split-Path -Leaf $f) in the release archives" }
}

$bin = Join-Path $env:CVC_INSTALL_DIR 'bin'
$lic = Join-Path $env:CVC_INSTALL_DIR 'share\licenses\ccache'
$doc = Join-Path $env:CVC_INSTALL_DIR 'share\doc\ccache'
New-Item -ItemType Directory -Force -Path $bin, $lic, $doc | Out-Null
Copy-Item -Force $exe (Join-Path $bin 'ccache.exe')
Copy-Item -Force $files[1..3] $lic
$sourceNote = @"
ccache $ver is upstream's release binary from
$base/$asset
unchanged. It is licensed under the GNU General Public License, version 3 or
later; ../../licenses/ccache/ holds the license texts and LICENSE.md, which
lists the code it includes and their licenses.

Its source is the v$ver tag of https://github.com/ccache/ccache:
  $base/$srcAsset

"@
[System.IO.File]::WriteAllText((Join-Path $doc 'SOURCE'), $sourceNote.Replace("`r`n", "`n"))

# Collect all of the output before looking at it: piping a native command
# into Select-Object -First stops it early under pwsh 7, which then reports a
# non-zero $LASTEXITCODE although the program itself succeeded.
$versionOut = @(& (Join-Path $bin 'ccache.exe') --version)
if ($LASTEXITCODE -ne 0) { throw "staged ccache.exe failed to run (exit code $LASTEXITCODE)" }
$versionOut[0]
if ($versionOut[0] -ne "ccache version $ver") { throw "staged ccache.exe reports '$($versionOut[0])', expected $ver" }
