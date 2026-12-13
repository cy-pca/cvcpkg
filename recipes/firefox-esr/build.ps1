#Requires -Version 5.1
# recipes/firefox-esr/build.ps1 — stage Mozilla's Firefox ESR release (windows).
#
# Same layout as build.sh: Mozilla's application directory goes to
# libexec\firefox-esr, unchanged except for distribution\policies.json (the
# DisableAppUpdate policy, so the prefix keeps the release cvcpkg installed).
# Mozilla ships Windows Firefox only as an installer. The full installer is a
# 7-Zip self-extracting archive whose core\ folder is the application
# directory. It is unpacked with Windows' own tar.exe (bsdtar/libarchive, in
# System32 since Windows 10 1803), which reads the 7z payload of the .exe
# directly: nothing from the installer runs, so no window opens and nothing
# is installed or registered. (The installer's own /ExtractDir= option gives
# the same 72 files, byte for byte, but shows its extraction window.) The
# installer is unpacked only after its sha256 matches release.lock and its
# Authenticode signature is Mozilla's.
#
# bin\firefox.cmd is a shim for people. WebDriver clients (geckodriver's
# --binary) need the real libexec\firefox-esr\firefox.exe.
#
# Runs under pwsh 7 or Windows PowerShell 5.1 (the #Requires line lets cvcpkg
# use 5.1 on a host without pwsh 7). Pure download, no compiler: like the
# other prebuilt recipes it does not source env-windows.ps1.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$lock = Join-Path $PSScriptRoot 'release.lock'
$lines = Get-Content -LiteralPath $lock | Where-Object { $_ -and -not $_.StartsWith('#') }
$release = ($lines | Where-Object { $_ -like 'release *' } | Select-Object -First 1)
if (-not $release) { throw 'firefox-esr: release.lock has no release line' }
$release = $release.Split(' ')[1]
$version = $release -replace 'esr$', ''
$base = "https://archive.mozilla.org/pub/firefox/releases/$release"

# An x64 PowerShell on an arm64 machine reports AMD64 in
# PROCESSOR_ARCHITECTURE and the real architecture in PROCESSOR_ARCHITEW6432.
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$key = switch ($arch) {
    'AMD64' { 'windows-x86_64' }
    'ARM64' { 'windows-arm64' }
    default { throw "firefox-esr: Mozilla publishes no Windows Firefox for $arch" }
}
$entry = $lines | Where-Object { $_ -like "$key *" } | Select-Object -First 1
if (-not $entry) { throw "firefox-esr: no $key entry in release.lock" }
$fields = $entry.Split(' ', 3)   # platform, sha256, archive path (may contain spaces)
$sha = $fields[1]
$url = "$base/" + ($fields[2] -replace ' ', '%20')

$setup = Join-Path $env:CVC_BUILD_DIR 'firefox-setup.exe'
Write-Host "Downloading $url ..."
Invoke-WebRequest -Uri $url -OutFile $setup -UseBasicParsing
$got = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
if ($got -ne $sha) { throw "sha256 mismatch for $($fields[2]): expected $sha, got $got" }
Write-Host "sha256 OK ($got)"

$sig = Get-AuthenticodeSignature $setup
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Mozilla Corporation') {
    throw "the installer is not validly signed by Mozilla Corporation: $($sig.Status) $($sig.SignerCertificate.Subject)"
}
Write-Host "Authenticode OK ($($sig.SignerCertificate.Subject))"

# System32's tar specifically: a Git or MSYS tar earlier on PATH cannot read 7z.
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
if (-not (Test-Path $tar)) { throw "firefox-esr: $tar (Windows 10 1803 or later) is needed to unpack the installer" }
$extract = Join-Path $env:CVC_BUILD_DIR 'extract'
if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
New-Item -ItemType Directory -Force -Path $extract | Out-Null
& $tar -x -f $setup -C $extract core
if ($LASTEXITCODE -ne 0) { throw "tar could not unpack the installer (exit code $LASTEXITCODE)" }
$core = Join-Path $extract 'core'
if (-not (Test-Path (Join-Path $core 'firefox.exe'))) { throw "no core\firefox.exe in the installer" }

$dest = Join-Path $env:CVC_INSTALL_DIR 'libexec\firefox-esr'
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Move-Item -LiteralPath $core -Destination $dest
Remove-Item -Force $setup

$dist = Join-Path $dest 'distribution'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$policies = "{`n  `"policies`": {`n    `"DisableAppUpdate`": true`n  }`n}`n"
[System.IO.File]::WriteAllText((Join-Path $dist 'policies.json'), $policies)

# Licence texts: Mozilla's archives carry none outside omni.ja (about:license).
$mplUrl = 'https://www.mozilla.org/media/MPL/2.0/index.txt'
$mplSha256 = '3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04'
$lic = Join-Path $env:CVC_INSTALL_DIR 'share\licenses\firefox-esr'
New-Item -ItemType Directory -Force -Path $lic | Out-Null
Write-Host "Downloading $mplUrl ..."
Invoke-WebRequest -Uri $mplUrl -OutFile (Join-Path $lic 'LICENSE') -UseBasicParsing
$got = (Get-FileHash (Join-Path $lic 'LICENSE') -Algorithm SHA256).Hash.ToLower()
if ($got -ne $mplSha256) { throw "sha256 mismatch for ${mplUrl}: got $got" }
$readme = @"
Firefox $release is Mozilla's release build, downloaded from
$base/
Firefox's own code is under the Mozilla Public License 2.0 (LICENSE). The
third-party components it includes, and their licences, are listed in
about:license in the browser (packed in libexec/firefox-esr's omni.ja).
Source: $base/source/firefox-$release.source.tar.xz

"@
[System.IO.File]::WriteAllText((Join-Path $lic 'README'), $readme.Replace("`r`n", "`n"))

$bin = Join-Path $env:CVC_INSTALL_DIR 'bin'
New-Item -ItemType Directory -Force -Path $bin | Out-Null
$shim = "@`"%~dp0..\libexec\firefox-esr\firefox.exe`" %*`r`n"
[System.IO.File]::WriteAllText((Join-Path $bin 'firefox.cmd'), $shim)

# Sanity check without starting Firefox (test.sh launches it).
$iniVer = (Get-Content -LiteralPath (Join-Path $dest 'application.ini') |
    Where-Object { $_ -like 'Version=*' } | Select-Object -First 1) -replace '^Version=', ''
if ($iniVer -ne $version) { throw "staged application.ini says Version=$iniVer, expected $version" }
Write-Host "Firefox $release staged under libexec\firefox-esr"
