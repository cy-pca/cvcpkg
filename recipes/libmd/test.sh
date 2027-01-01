#!/usr/bin/env bash
# recipes/libmd/test.sh — check the installed libmd by building a consumer against
# it, from a copy of the prefix, and running it after that copy has moved again.
#
# The consumer is compiled with the flags the copy's libmd.pc gives (pkg-config,
# a build dependency, so it is on PATH here), linked with the RUNPATH
# $ORIGIN/../lib a relocatable tool in the prefix would have, and placed in the
# copy's bin/.  The copy is then moved, so the run finds libmd only through that
# $ORIGIN.  It checks, with known answers from RFC 1319/1320/1321, FIPS 180-4 and
# FIPS 202 (the same values as Python's hashlib):
#   - every digest family on "abc": MD2, MD4, MD5, RIPEMD-160, SHA-1, SHA-224/256/
#     384/512, SHA-512/224, SHA-512/256, SHA3-224/256/384/512, SHAKE128/256;
#   - a million "a"s fed in 1000-byte updates (MD5, SHA-1, SHA3-256, SHA-512/224);
#   - SHA512_224Final writes 28 bytes and no more (upstream fixed an overrun before 1.3.0);
#   - SHA3_Selftest();
#   - the file helpers on a file test.sh writes, against coreutils:
#     SHA256File, SHA512File, SHA1File, and MD5FileChunk on bytes 1000..5999.
# SHA-3 and SHAKE are new in libmd 1.2.0 and SHA-512/224 in 1.3.0, so the consumer
# can neither build against nor load an older libmd, such as Ubuntu 24.04's
# libmd0 1.1.0 in /usr/lib.  A shared build must also need nothing but libc and
# carry no RUNPATH that is not $ORIGIN-relative; a static build's consumer must
# not need libmd.so at all.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- libmd test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for h in md2.h md4.h md5.h ripemd.h rmd160.h sha.h sha1.h sha2.h sha256.h sha512.h sha3.h; do
    test -f "${P}/include/${h}" || fail "include/${h} missing"
done
test -f "${P}/lib/pkgconfig/libmd.pc" || fail "lib/pkgconfig/libmd.pc missing"
test -f "${P}/share/man/man3/md5.3" || fail "share/man/man3/md5.3 missing"
test -f "${P}/share/man/man7/libmd.7" || fail "share/man/man7/libmd.7 missing"
if [[ -e "${P}/lib/libmd.so.0" ]]; then
    link=shared
elif [[ -f "${P}/lib/libmd.a" ]]; then
    link=static
else
    fail "neither lib/libmd.so.0 nor lib/libmd.a installed"
fi
grep -q '^Version: 1\.3\.0$' "${P}/lib/pkgconfig/libmd.pc" || fail "libmd.pc is not version 1.3.0"
if grep -q -F "${P}" "${P}/lib/pkgconfig/libmd.pc"; then
    fail "libmd.pc names the install directory ${P}"
fi
[[ -z "$(find "${P}" -name '*.la')" ]] || fail "libtool archives installed"
ok "headers, libmd.pc (1.3.0, no absolute prefix), man pages and the ${link} library present"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no consumer build on ${CVC_PLATFORM}"; exit 0 ;;
esac

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"

# Only the copy's libmd.pc: PKG_CONFIG_LIBDIR replaces the default search path, so a
# host libmd-dev cannot answer.
pc() { PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" PKG_CONFIG_PATH="" pkg-config "$@"; }
v="$(pc --modversion libmd)" || fail "pkg-config cannot read the copy's libmd.pc"
[[ "${v}" == "1.3.0" ]] || fail "pkg-config says libmd ${v}, not 1.3.0"
_static=()
[[ "${link}" == static ]] && _static=(--static)
read -r -a cflags <<<"$(pc --cflags libmd)"
read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs libmd)"
_inc="" _libdir=""
for f in "${cflags[@]}"; do [[ "${f}" == -I* ]] && _inc="${f#-I}"; done
for f in "${libs[@]}"; do [[ "${f}" == -L* ]] && _libdir="${f#-L}"; done
[[ -n "${_inc}" && "$(cd "${_inc}" && pwd -P)" == "$(cd "${M}/include" && pwd -P)" ]] \
    || fail "libmd.pc's include directory '${_inc}' is not the copy's include/"
[[ -n "${_libdir}" && "$(cd "${_libdir}" && pwd -P)" == "$(cd "${M}/lib" && pwd -P)" ]] \
    || fail "libmd.pc's library directory '${_libdir}' is not the copy's lib/"
ok "pkg-config reads the copy's libmd.pc: ${cflags[*]} ${libs[*]}"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <md2.h>
#include <md4.h>
#include <md5.h>
#include <rmd160.h>
#include <sha1.h>
#include <sha2.h>
#include <sha3.h>

static int failures;

static void hex(const uint8_t *d, size_t n, char *out)
{
    static const char x[] = "0123456789abcdef";
    for (size_t i = 0; i < n; i++) {
        out[2 * i] = x[d[i] >> 4];
        out[2 * i + 1] = x[d[i] & 15];
    }
    out[2 * n] = '\0';
}

static void expect(const char *what, const char *got, const char *want)
{
    if (got == NULL || strcmp(got, want) != 0) {
        fprintf(stderr, "  %s: got %s, want %s\n", what, got ? got : "(null)", want);
        failures++;
    }
}

static void expect_raw(const char *what, const uint8_t *d, size_t n, const char *want)
{
    char buf[2 * 256 + 1];
    hex(d, n, buf);
    expect(what, buf, want);
}

static const uint8_t abc[] = "abc";
#define ABC abc, 3

int main(int argc, char **argv)
{
    char s[2 * 64 + 1];
    uint8_t d[64 + 8];

    if (argc != 6) {
        fprintf(stderr, "usage: %s FILE SHA256 SHA512 SHA1 MD5-OF-1000..5999\n", argv[0]);
        return 2;
    }

    /* The *Data helpers, one per family that has them. */
    expect("MD2", MD2Data(ABC, s), "da853b0d3f88d99b30283a69e6ded6bb");
    expect("MD4", MD4Data(ABC, s), "a448017aaf21d8525fc10ae87aa6729d");
    expect("MD5", MD5Data(ABC, s), "900150983cd24fb0d6963f7d28e17f72");
    expect("RMD160", RMD160Data(ABC, s), "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc");
    expect("SHA1", SHA1Data(ABC, s), "a9993e364706816aba3e25717850c26c9cd0d89d");
    expect("SHA224", SHA224Data(ABC, s),
           "23097d223405d8228642a477bda255b32aadbce4bda0b3f7e36c9da7");
    expect("SHA256", SHA256Data(ABC, s),
           "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    expect("SHA384", SHA384Data(ABC, s),
           "cb00753f45a35e8bb5a03d699ac65007272c32ab0eded163"
           "1a8b605a43ff5bed8086072ba1e7cc2358baeca134c825a7");
    expect("SHA512", SHA512Data(ABC, s),
           "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
           "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f");
    expect("SHA512/224", SHA512_224Data(ABC, s),
           "4634270f707b6a54daae7530460842e20e37ed265ceee9a43e8924aa");
    expect("SHA512/256", SHA512_256Data(ABC, s),
           "53048e2681941ef99b2e29b76b4c7dabe4c2d0c634fc6d46e0e2f13107e7af23");

    /* SHA-3 and SHAKE have only Init/Update/Final. */
    {
        SHA3_224_CTX c224; SHA3_256_CTX c256; SHA3_384_CTX c384; SHA3_512_CTX c512;
        SHAKE128_CTX k128; SHAKE256_CTX k256;
        SHA3_224_Init(&c224); SHA3_224_Update(&c224, ABC); SHA3_224_Final(d, &c224);
        expect_raw("SHA3-224", d, 28, "e642824c3f8cf24ad09234ee7d3c766fc9a3a5168d0c94ad73b46fdf");
        SHA3_256_Init(&c256); SHA3_256_Update(&c256, ABC); SHA3_256_Final(d, &c256);
        expect_raw("SHA3-256", d, 32,
                   "3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532");
        SHA3_384_Init(&c384); SHA3_384_Update(&c384, ABC); SHA3_384_Final(d, &c384);
        expect_raw("SHA3-384", d, 48,
                   "ec01498288516fc926459f58e2c6ad8df9b473cb0fc08c25"
                   "96da7cf0e49be4b298d88cea927ac7f539f1edf228376d25");
        SHA3_512_Init(&c512); SHA3_512_Update(&c512, ABC); SHA3_512_Final(d, &c512);
        expect_raw("SHA3-512", d, 64,
                   "b751850b1a57168a5693cd924b6b096e08f621827444f70d884f5d0240d2712e"
                   "10e116e9192af3c91a7ec57647e3934057340b4cf408d5a56592f8274eec53f0");
        SHAKE128_Init(&k128); SHAKE128_Final(d, 32, &k128);
        expect_raw("SHAKE128('', 32)", d, 32,
                   "7f9c2ba4e88f827d616045507605853ed73b8093f6efbc88eb1a6eacfa66ef26");
        SHAKE256_Init(&k256); SHAKE256_Update(&k256, ABC); SHAKE256_Final(d, 64, &k256);
        expect_raw("SHAKE256('abc', 64)", d, 64,
                   "483366601360a8771c6863080cc4114d8db44530f8f1e1ee4f94ea37e78b5739"
                   "d5a15bef186a5386c75744c0527e1faa9f8726e462a12a4feb06bd8801e751e4");
    }
    if (SHA3_Selftest() != 0) {
        fprintf(stderr, "  SHA3_Selftest failed\n");
        failures++;
    }

    /* A million "a"s, in 1000-byte updates. */
    {
        uint8_t a[1000];
        MD5_CTX m5; SHA1_CTX s1; SHA3_256_CTX s3; SHA2_CTX s2;
        memset(a, 'a', sizeof a);
        MD5Init(&m5); SHA1Init(&s1); SHA3_256_Init(&s3); SHA512_224Init(&s2);
        for (int i = 0; i < 1000; i++) {
            MD5Update(&m5, a, sizeof a);
            SHA1Update(&s1, a, sizeof a);
            SHA3_256_Update(&s3, a, sizeof a);
            SHA512_224Update(&s2, a, sizeof a);
        }
        expect("MD5(1M a)", MD5End(&m5, s), "7707d6ae4e027c70eea2a935c2296f21");
        expect("SHA1(1M a)", SHA1End(&s1, s), "34aa973cd4c4daa4f61eeb2bdbad27316534016f");
        SHA3_256_Final(d, &s3);
        expect_raw("SHA3-256(1M a)", d, 32,
                   "5c8875ae474a3634ba4fd55ec85bffd661f32aca75c6d699d0cdcb6c115891c1");
        expect("SHA512/224(1M a)", SHA512_224End(&s2, s),
               "37ab331d76f0d36de422bd0edeb22a28accd487b7a8453ae965dd287");
    }

    /* SHA512_224Final fills SHA512_224_DIGEST_LENGTH bytes and nothing after them. */
    {
        SHA2_CTX c;
        memset(d, 0xa5, sizeof d);
        SHA512_224Init(&c); SHA512_224Update(&c, ABC); SHA512_224Final(d, &c);
        expect_raw("SHA512_224Final", d, SHA512_224_DIGEST_LENGTH,
                   "4634270f707b6a54daae7530460842e20e37ed265ceee9a43e8924aa");
        for (size_t i = SHA512_224_DIGEST_LENGTH; i < sizeof d; i++) {
            if (d[i] != 0xa5) {
                fprintf(stderr, "  SHA512_224Final wrote past its %d bytes (byte %zu)\n",
                        SHA512_224_DIGEST_LENGTH, i);
                failures++;
                break;
            }
        }
    }

    /* The file helpers, against coreutils. */
    expect("SHA256File", SHA256File(argv[1], s), argv[2]);
    expect("SHA512File", SHA512File(argv[1], s), argv[3]);
    expect("SHA1File", SHA1File(argv[1], s), argv[4]);
    expect("MD5FileChunk(1000, 5000)", MD5FileChunk(argv[1], s, 1000, 5000), argv[5]);
    if (SHA256File("/nonexistent/libmd-test", s) != NULL) {
        fprintf(stderr, "  SHA256File on a missing file did not fail\n");
        failures++;
    }

    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("all digests match");
    return 0;
}
C

# $ORIGIN/../lib, as a tool in the prefix's bin/ would link.  Single-quoted: the
# compiler gets the literal $ORIGIN.  (libmd itself installs no bin/.)
mkdir -p "${M}/bin"
"${CC_BIN}" -O2 -Wall -Werror "${cflags[@]}" "${T}/check.c" -o "${M}/bin/libmd-check" \
    "${libs[@]}" -Wl,-rpath,'$ORIGIN/../lib' \
    || fail "the consumer does not build against the copy's libmd"
ok "a consumer builds against the copy's headers and ${link} library"

# Move the copy, so nothing can come from where the consumer was linked.
mv "${M}" "${T}/moved"
M="${T}/moved"

seq 1 30000 > "${T}/data"
want_sha256="$(sha256sum < "${T}/data")"; want_sha256="${want_sha256%% *}"
want_sha512="$(sha512sum < "${T}/data")"; want_sha512="${want_sha512%% *}"
want_sha1="$(sha1sum < "${T}/data")";     want_sha1="${want_sha1%% *}"
want_chunk="$(head -c 6000 "${T}/data" | tail -c 5000 | md5sum)"; want_chunk="${want_chunk%% *}"

out="$(env -u LD_LIBRARY_PATH -u LD_PRELOAD "${M}/bin/libmd-check" "${T}/data" \
        "${want_sha256}" "${want_sha512}" "${want_sha1}" "${want_chunk}" 2>&1)" \
    || fail "digest checks, from the moved copy:"$'\n'"${out}"
ok "MD2/MD4/MD5/RIPEMD-160/SHA-1/SHA-2/SHA-3/SHAKE known answers, SHA3_Selftest, the file helpers (${out})"

if [[ "${link}" == shared ]]; then
    resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/libmd-check" \
        | sed -n 's/^[[:space:]]*libmd\.so\.0 => \([^ ]*\).*/\1/p')"
    [[ -n "${resolved}" ]] || fail "the consumer does not load libmd.so.0"
    [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "$(cd "${M}/lib" && pwd -P)" ]] \
        || fail "the consumer loads libmd from '${resolved}', not the moved prefix"
    ok "the consumer loads libmd.so.0 from the moved prefix (${resolved#"${T}"/})"

    lib="$(readlink -f "${M}/lib/libmd.so.0")"
    dyn="$(readelf -d "${lib}")"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        case "${n}" in
            libc.so.*) ;;
            *) fail "libmd.so.0 needs ${n}" ;;
        esac
    done
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] \
            || fail "libmd.so.0 has the RUNPATH entry '${e}'"
    done
    ok "libmd.so.0 needs only libc; RUNPATH '${rpath}'"
else
    # From a variable: with pipefail, `readelf | grep -q` fails when grep stops early.
    dyn="$(readelf -d "${M}/bin/libmd-check")"
    if grep -q 'NEEDED.*\[libmd\.so' <<<"${dyn}"; then
        fail "the consumer of a static libmd needs libmd.so"
    fi
    ok "the consumer links lib/libmd.a statically"
fi

# The man pages' per-function aliases are relative symlinks, so they move too.
broken="$(find "${M}/share/man" -type l ! -exec test -e {} \; -print)"
[[ -z "${broken}" ]] || fail "man page links broken in the moved prefix: ${broken}"
# (Upstream's man/Makefile.am has no SHA512_224* aliases; sha2.3 documents them.)
for a in MD5Init SHA256File SHA3_256_Init SHAKE128_Final; do
    test -e "${M}/share/man/man3/${a}.3" || fail "share/man/man3/${a}.3 missing"
done
ok "man page aliases resolve in the moved prefix"

echo "-- libmd test passed --"
