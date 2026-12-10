#!/usr/bin/env bash
# recipes/ccache/test.sh — smoke test the staged ccache.
#
#  1. `ccache --version` reports the pinned release.
#  2. It caches (linux, macos, where the host has a C compiler): the same
#     compile, run twice through ccache in a fresh cache from two different
#     build directories, is a miss and then a hit, with the same object. The
#     second directory hits only because CCACHE_BASEDIR makes the paths under
#     it relative, which is how a build in a fresh temporary tree reuses a
#     cache.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="4.14.4"

echo "-- ccache smoke test (${CVC_PLATFORM:-native}) --"

CC_BIN="${CVC_INSTALL_DIR}/bin/ccache"
[ -f "${CC_BIN}.exe" ] && CC_BIN="${CC_BIN}.exe"
[ -x "${CC_BIN}" ] || { echo "FAIL: ${CC_BIN} missing or not executable"; exit 1; }

first="$("${CC_BIN}" --version 2>&1 | tr -d '\r' | head -1)"
echo "  ${first}"
[ "${first}" = "ccache version ${EXPECT_VER}" ] || { echo "FAIL: expected ccache version ${EXPECT_VER}"; exit 1; }
echo "  OK: ccache ${EXPECT_VER}"

case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
        echo "  skipped: the compile check (no POSIX C compiler is assumed on Windows)"
        echo "-- ccache smoke test passed --"
        exit 0 ;;
esac

CC_HOST=""
for c in cc gcc clang; do
    if command -v "${c}" >/dev/null 2>&1; then CC_HOST="${c}"; break; fi
done
if [ -z "${CC_HOST}" ]; then
    echo "  skipped: the compile check (no C compiler on PATH)"
    echo "-- ccache smoke test passed --"
    exit 0
fi

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
export CCACHE_DIR="${T}/cache"
export CCACHE_BASEDIR="${T}/work"
export CCACHE_NOHASHDIR=1
unset CCACHE_DISABLE CCACHE_RECACHE CCACHE_READONLY
mkdir -p "${T}/work/a/inc" "${T}/work/b/inc"
for d in a b; do
    printf '#define ANSWER 42\n' > "${T}/work/${d}/inc/answer.h"
    printf '#include "answer.h"\nint answer(void) { return ANSWER; }\n' > "${T}/work/${d}/t.c"
done

stat_of() {  # $1 = counter name in --print-stats
    "${CC_BIN}" --print-stats | awk -v k="$1" '$1 == k { print $2 }'
}

"${CC_BIN}" -z >/dev/null
for d in a b; do
    ( cd "${T}/work/${d}" && "${CC_BIN}" "${CC_HOST}" -g -c -I"${T}/work/${d}/inc" "${T}/work/${d}/t.c" -o t.o )
done
misses="$(stat_of cache_miss)"
hits="$(( $(stat_of direct_cache_hit) + $(stat_of preprocessed_cache_hit) ))"
echo "  ${CC_HOST}: ${misses} miss, ${hits} hit"
[ "${misses}" = 1 ] && [ "${hits}" = 1 ] || { "${CC_BIN}" -s -v; echo "FAIL: expected one miss, then one hit"; exit 1; }
cmp "${T}/work/a/t.o" "${T}/work/b/t.o" || { echo "FAIL: the cached object differs"; exit 1; }
echo "  OK: the second build directory hit the cache"

echo "-- ccache smoke test passed --"
