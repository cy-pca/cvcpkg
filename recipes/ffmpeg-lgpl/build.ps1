# recipes/ffmpeg-lgpl/build.ps1 — build a strict LGPL-2.1 FFmpeg on Windows
# via MSYS2/MinGW64.
#
# LGPL counterpart to the `ffmpeg` recipe: no --enable-gpl, no
# --enable-version3, no x264/x265, no OpenSSL, so the result is
# LGPL-2.1-or-later and links into LGPL-2.1 libcvc without relicensing it.
# H.264/HEVC DECODE still works via FFmpeg's native LGPL decoders (x264/x265
# are GPL encoders only).  HTTPS/TLS uses SChannel, the OS-native Windows TLS
# stack — no OpenSSL, no external TLS library, no license impact.  Kept: Opus,
# MP3, Vorbis, VP8/VP9, AV1 (dav1d), WebP, freetype, bzip2, lzma.
# Given up vs `ffmpeg`: H.264/HEVC encode, and on Windows the parts that load
# user32, gdi32 or ole32 (see the configure flags below).
#
# All codec/library dependencies must be pre-built and available in
# CVC_DEPS_PREFIX (declared as depends.build in recipe.yaml).
$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. "$scriptDir\..\_common\env-windows.ps1"

$bash       = Get-CvcGitBash
$msysPrefix = ConvertTo-CvcMsysPath $env:CVC_INSTALL_DIR
$msysSource = ConvertTo-CvcMsysPath $env:CVC_SOURCE_DIR
$msysBuild  = ConvertTo-CvcMsysPath $env:CVC_BUILD_DIR
$msysDeps   = if ($env:CVC_DEPS_PREFIX) { ConvertTo-CvcMsysPath $env:CVC_DEPS_PREFIX } else { '' }
$jobs       = if ($env:CVC_JOBS) { [int]$env:CVC_JOBS } else { 4 }
if ($jobs -le 0) { $jobs = 4 }

New-Item -ItemType Directory -Force -Path $env:CVC_BUILD_DIR | Out-Null

$env:MSYSTEM          = 'MINGW64'
# No MSYS_NO_PATHCONV: configure and make (an MSYS binary) work in /c/... paths,
# and the MSYS runtime converts /c/... and /tmp/... arguments when it starts a
# native program.  With conversion off, cvcpkg's native MinGW gcc got them
# literally: "cc1.exe: fatal error: /tmp/ffconf.XXXXXXXX/test.c: No such file
# or directory".  (Drive-letter paths instead would put C:/ into make rules.)
Remove-Item Env:MSYS_NO_PATHCONV -ErrorAction SilentlyContinue
$env:CHERE_INVOKING   = '1'

# Clear MSVC env so MinGW-w64 gcc is selected by FFmpeg's configure.
'CC','CXX','LD','AR','NM','RANLIB','CFLAGS','CXXFLAGS','LDFLAGS' |
    ForEach-Object { Remove-Item "Env:$_" -ErrorAction SilentlyContinue }

# cvcpkg's mingw-w64-gcc is staged into CVC_BUILD_PREFIX, the codec libraries
# into CVC_DEPS_PREFIX; search both, build prefix first.  Only the deps prefix
# was on PATH, and as a prefix to `mkdir -p` the assignments reached only mkdir,
# so configure found no compiler ("x86_64-w64-mingw32-gcc: command not found",
# populate job 22643).  Export them, as recipes/x264/build.ps1 does.
$toolRoots = @($env:CVC_BUILD_PREFIX, $env:CVC_DEPS_PREFIX) | Where-Object { $_ }
$msysRoots = $toolRoots | ForEach-Object { ConvertTo-CvcMsysPath $_ }
$depsFlag = ''
if ($msysRoots) {
    $binPath = ($msysRoots | ForEach-Object { "$_/bin" }) -join ':'
    # cvcpkg's pkg-config is a native Windows program, and MSYS converts no
    # environment variable but PATH: give it C:/... entries, ';'-separated.
    $pcPath  = ($toolRoots | ForEach-Object { ($_ -replace '\\', '/') + '/lib/pkgconfig' }) -join ';'
    $depsFlag = "export PATH='${binPath}:'`$PATH PKG_CONFIG_PATH='$pcPath'; "
}

# --cross-prefix only when the cross-named binutils exist: cvcpkg's
# mingw-w64-gcc ships x86_64-w64-mingw32-gcc but plain-named binutils.  Name
# pkg-config outright, or configure looks for x86_64-w64-mingw32-pkg-config.
$crossFlag = ''
foreach ($r in $toolRoots) {
    if (Test-Path (Join-Path $r 'bin\x86_64-w64-mingw32-strings.exe')) {
        $crossFlag = '--cross-prefix=x86_64-w64-mingw32-'
        break
    }
}

$sharedFlags = if ($env:CVC_LINK -eq 'static') {
    '--enable-static --disable-shared'
} else {
    '--disable-static --enable-shared'
}

# Build in a separate directory (FFmpeg's configure supports out-of-tree).
# No --enable-gpl / --enable-version3 / x264 / x265 / openssl: LGPL-2.1.
# TLS comes from SChannel (the OS-native Windows TLS), so no external TLS lib
# is linked.  PNG/(M)JPEG are native FFmpeg codecs, so there is no
# --enable-libpng / --enable-libjpeg switch — only WebP is external.
# cvcpkg's Windows libvpx is a static MinGW libvpx.a whose thread code calls
# pthreads, so configure's libvpx check failed with undefined pthread_* symbols.
# Link winpthreads statically: cvcpkg ships no MinGW runtime DLLs.
#
# Nothing here may import user32, gdi32 or ole32, even through another DLL.
# libcvc decodes media for sandboxed applications in a process of its own
# (ari-sandbox-media) under win32k lockdown, which refuses to load user32 and
# gdi32 (ole32 imports both).  cvc.3 had them: avutil imported user32 for DXVA2
# (GetDesktopWindow), avcodec ole32 for Media Foundation, and avdevice user32,
# gdi32, ole32 and avicap32 for its capture devices.  So, on Windows:
#   - no DXVA2, D3D11VA or D3D12VA hardware decode, which also takes the
#     ddagrab filter (Direct3D works through win32k, so it cannot run under
#     the lockdown either).  The decoders run on the CPU, as everywhere else.
#   - no Media Foundation codecs (h264_mf, hevc_mf, aac_mf, mp3_mf, ac3_mf).
#   - no dshow, gdigrab or vfwcap input devices, and no SDL2 output device.
# libcvc uses none of them; its recorder's H.264 comes from libx264/libopenh264
# when an FFmpeg has them, and its camera capture is SDL3's.
$configureCmd = @"
$depsFlag mkdir -p '$msysBuild' && cd '$msysBuild' && \
  '$msysSource/configure' \
    --prefix='$msysPrefix' \
    --target-os=mingw32 \
    --arch=x86_64 \
    $crossFlag \
    --pkg-config=pkg-config \
    --enable-pic \
    $sharedFlags \
    --disable-programs \
    --disable-doc \
    --disable-debug \
    --enable-libopus \
    --enable-libmp3lame \
    --enable-libvorbis \
    --enable-libvpx \
    --enable-libdav1d \
    --enable-libwebp \
    --enable-libfreetype \
    --enable-schannel \
    --enable-zlib \
    --enable-bzlib \
    --enable-lzma \
    --enable-w32threads \
    --extra-libs=-l:libpthread.a \
    --disable-dxva2 \
    --disable-d3d11va \
    --disable-d3d12va \
    --disable-mediafoundation \
    --disable-sdl2 \
    --disable-indev=dshow,gdigrab,vfwcap \
  && make -j $jobs \
  && make install
"@

Write-Host "cvcpkg: bash -lc <ffmpeg-lgpl configure + make>"
& $bash -lc $configureCmd
if ($LASTEXITCODE -ne 0) {
    $cfgLog = Join-Path $env:CVC_BUILD_DIR 'ffbuild\config.log'
    if (Test-Path $cfgLog) {
        Write-Host '--- config.log (last 80 lines) ---'
        Get-Content $cfgLog -Tail 80 | Write-Host
    }
    throw 'FFmpeg (LGPL) build failed'
}

# FFmpeg's MinGW install puts the MSVC import libraries (avcodec.lib, ...) in
# bin\ beside the DLLs; MSVC consumers, and package.files, look in lib\.
Get-ChildItem -Path (Join-Path $env:CVC_INSTALL_DIR 'bin') -Filter '*.lib' -File |
    Move-Item -Destination (Join-Path $env:CVC_INSTALL_DIR 'lib') -Force

Invoke-CvcRewriteInstallPaths
