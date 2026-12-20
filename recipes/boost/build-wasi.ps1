# recipes/boost/build-wasi.ps1 — cross-compile Boost to wasm32-wasi.
# Windows-host twin of build-wasi.sh; see that script for why each library
# is excluded on wasm32-wasip1.
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. "$scriptDir\..\_common\env-wasi.ps1"


# Boost.Iostreams keeps zlib only, as in build-wasi.sh and build.sh: the
# bzip2/lzma/zstd probes would take whatever CMake config the prefix holds.
Invoke-CvcWasiCMakeBuild -ExtraArgs @(
    '-DBOOST_ENABLE_CMAKE=ON',
    '-DBUILD_TESTING=OFF',
    '-DBOOST_INSTALL_LAYOUT=system',
    '-DBOOST_EXCLUDE_LIBRARIES=context;coroutine;fiber;stacktrace;asio;cobalt;log;process;beast;thread;contract;test;locale;wave;filesystem',
    '-DBOOST_IOSTREAMS_ENABLE_ZLIB=ON',
    '-DBOOST_IOSTREAMS_ENABLE_BZIP2=OFF',
    '-DBOOST_IOSTREAMS_ENABLE_LZMA=OFF',
    '-DBOOST_IOSTREAMS_ENABLE_ZSTD=OFF'
)
