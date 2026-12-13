#Requires -Version 5.1
# recipes/geckodriver/build.ps1 — stage Mozilla's geckodriver release binary (windows).
#
# Runs under pwsh 7 or Windows PowerShell 5.1 (the #Requires line lets cvcpkg
# use 5.1 on a host without pwsh 7), so it sticks to cmdlets both have.
# Same as build.sh: download the release zip for this host, verify its pinned
# sha256, refuse a geckodriver.exe that is not validly Authenticode-signed by
# Mozilla, and install it unchanged as bin\geckodriver.exe with the MPL-2.0
# text and a pointer to the source. Pure download, no compiler: like the
# other prebuilt recipes it does not source env-windows.ps1.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# Keep in step with build.sh and recipe.yaml's source.artifacts.
$ver = '0.37.1'
$srcRev = '300705c65d1b'
$base = "https://github.com/mozilla/geckodriver/releases/download/v$ver"
$mplUrl = 'https://www.mozilla.org/media/MPL/2.0/index.txt'
$mplSha256 = '3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04'

# An x64 PowerShell on an arm64 machine reports AMD64 in
# PROCESSOR_ARCHITECTURE and the real architecture in PROCESSOR_ARCHITEW6432.
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
switch ($arch) {
    'AMD64' {
        $asset = "geckodriver-v$ver-win64.zip"
        $sha = 'dfed9315abe8d2fbc1b6161a2ee8002452e79cf05ee92fdc653a4e26bc35edd8'
    }
    'ARM64' {
        $asset = "geckodriver-v$ver-win-aarch64.zip"
        $sha = '30889cca635b794b327a59664ac9657bc338e62e1c66d01e40a8c422ff524057'
    }
    default { throw "geckodriver: no Windows binary pinned for $arch" }
}

function Get-Pinned([string]$Url, [string]$OutFile, [string]$Expected) {
    Write-Host "Downloading $Url ..."
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
    $got = (Get-FileHash $OutFile -Algorithm SHA256).Hash.ToLower()
    if ($got -ne $Expected) { throw "sha256 mismatch for ${Url}: expected $Expected, got $got" }
    Write-Host "sha256 OK ($got)"
}

$zip = Join-Path $env:CVC_BUILD_DIR $asset
Get-Pinned "$base/$asset" $zip $sha

$extract = Join-Path $env:CVC_BUILD_DIR 'extract'
if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
Expand-Archive -Path $zip -DestinationPath $extract -Force
$exe = Join-Path $extract 'geckodriver.exe'
if (-not (Test-Path $exe)) { throw "no geckodriver.exe in $asset" }

$sig = Get-AuthenticodeSignature $exe
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Mozilla Corporation') {
    throw "geckodriver.exe is not validly signed by Mozilla Corporation: $($sig.Status) $($sig.SignerCertificate.Subject)"
}
Write-Host "Authenticode OK ($($sig.SignerCertificate.Subject))"

$bin = Join-Path $env:CVC_INSTALL_DIR 'bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item -Force $exe (Join-Path $bin 'geckodriver.exe')

$lic = Join-Path $env:CVC_INSTALL_DIR 'share\licenses\geckodriver'
$doc = Join-Path $env:CVC_INSTALL_DIR 'share\doc\geckodriver'
New-Item -ItemType Directory -Force -Path $lic, $doc | Out-Null
Get-Pinned $mplUrl (Join-Path $lic 'LICENSE') $mplSha256
$source = @"
geckodriver $ver is Mozilla's release binary from
$base/$asset
unchanged. It is licensed under the Mozilla Public License 2.0 (../../licenses/geckodriver/LICENSE).

Its source is testing/geckodriver in mozilla-central, changeset ${srcRev}:
  https://hg.mozilla.org/mozilla-central/file/$srcRev/testing/geckodriver
  https://hg.mozilla.org/mozilla-central/archive/$srcRev.tar.gz/testing/geckodriver/

"@
[System.IO.File]::WriteAllText((Join-Path $doc 'SOURCE'), $source.Replace("`r`n", "`n"))

# Collect all of the output before looking at it: piping a native command
# into Select-Object -First stops it early under pwsh 7, which then reports a
# non-zero $LASTEXITCODE although geckodriver itself succeeded.
$versionOut = @(& (Join-Path $bin 'geckodriver.exe') --version)
if ($LASTEXITCODE -ne 0) { throw "staged geckodriver.exe failed to run (exit code $LASTEXITCODE)" }
$versionOut[0]
if ($versionOut[0] -notlike "geckodriver $ver *") { throw "staged geckodriver.exe reports '$($versionOut[0])', expected $ver" }
