#!/usr/bin/env bash
# recipes/socat/build.sh — build socat 1.8.1.3 (autotools) against the prefix's
# OpenSSL, without readline or libwrap.
#
# The release tarball ships a generated ./configure.  socat's configure quietly
# builds without OpenSSL when it cannot find it, and links whatever optional
# library the build host has (readline, libwrap, libbsd), so every optional
# library is named here and the result is checked after the build.  See the
# notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"    # CC, CVC_BUILD_TYPE, cvc_make_origin_rpath

: "${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set (the prefix holding openssl)}"

if [[ ! -f "${CVC_DEPS_PREFIX}/include/openssl/ssl.h" ]]; then
    echo "error: no OpenSSL headers in ${CVC_DEPS_PREFIX}/include (openssl is a runtime dependency)" >&2
    exit 1
fi

# Release builds -O2 with no debug information; Debug -O0 -g, for gdb.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _opt="-O0 -g" ;;
    *)        _debug=0; _opt="-O2" ;;
esac
export CFLAGS="${_opt}${CFLAGS:+ ${CFLAGS}}"
# The prefix's OpenSSL headers and libraries come before the host's (Ubuntu's
# libssl-dev puts its own in /usr/include and the default library path).  The
# programs find libssl/libcrypto through $ORIGIN/../lib in any relocated prefix;
# the flag goes through make, so it is spelled for make (cvc_make_origin_rpath).
export CPPFLAGS="-I${CVC_DEPS_PREFIX}/include${CPPFLAGS:+ ${CPPFLAGS}}"
_origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
export LDFLAGS="-L${CVC_DEPS_PREFIX}/lib ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

# The compiler must read the prefix's <openssl/...>, not the host's.
# shellcheck disable=SC2086  # CC and CPPFLAGS are word lists
_sslv="$(printf '#include <openssl/opensslv.h>\n' | ${CC} ${CPPFLAGS} -x c -M - 2>/dev/null || true)"
case "${_sslv}" in
    *"${CVC_DEPS_PREFIX}/include/openssl/opensslv.h"*) ;;
    *) echo "error: <openssl/opensslv.h> does not come from ${CVC_DEPS_PREFIX}/include" >&2; exit 1 ;;
esac

cd "${CVC_SOURCE_DIR}"

# --disable-readline: no readline (the READLINE address), so no libreadline or
# libncurses/libtinfo at run time.  --disable-libwrap: no tcp_wrappers (the
# libwrap options).  OpenSSL is on by default; configure takes the prefix's from
# CPPFLAGS/LDFLAGS.  The ac_cv_lib_bsd_* values keep configure from adding
# -lbsd for openpty()/flock() when the host has libbsd-dev: glibc has both.
./configure --prefix="${CVC_INSTALL_DIR}" \
    --disable-readline \
    --disable-libwrap \
    ac_cv_lib_bsd_openpty=no \
    ac_cv_lib_bsd_flock=no

# configure goes on without OpenSSL when it finds no usable one (WITH_OPENSSL
# needs both the header and the library); fail here instead.  And neither
# readline nor libwrap may have come in.
if ! grep -q -x -F '#define WITH_OPENSSL 1' config.h; then
    echo "error: configure found no usable OpenSSL in ${CVC_DEPS_PREFIX} (config.h has no WITH_OPENSSL)" >&2
    exit 1
fi
for _feature in WITH_READLINE WITH_LIBWRAP; do
    if grep -q -E "^#define ${_feature}( |$)" config.h; then
        echo "error: config.h defines ${_feature}" >&2
        exit 1
    fi
done

# doc/socat.1 is in the tarball; make only tries yodl2man for it (and ignores a
# failure) when the copied tree's timestamps make socat.yo look newer.
make -j "${CVC_JOBS}"
make install

# Release: no debug information, whatever CFLAGS came from the environment
# (symbols kept, so a backtrace still names functions).  Debug keeps it.  Fail
# here if a program came out otherwise.
_progs=(socat1 procan filan)
for _p in "${_progs[@]}"; do
    _b="${CVC_INSTALL_DIR}/bin/${_p}"
    [[ -f "${_b}" && ! -L "${_b}" ]] || { echo "error: bin/${_p} was not installed" >&2; exit 1; }
    (( _debug )) || "${STRIP:-strip}" --strip-debug "${_b}"
    if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
    if (( _has != _debug )); then
        echo "error: bin/${_p} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
        exit 1
    fi
done
[[ "$(readlink "${CVC_INSTALL_DIR}/bin/socat")" == socat1 ]] \
    || { echo "error: bin/socat is not the symlink to socat1 that make install creates" >&2; exit 1; }

# Fail here, not in a container, if the run path or the libraries are wrong:
# socat1 must load the prefix's libssl and libcrypto through $ORIGIN/../lib (a
# make-mangled "RIGIN" or the build prefix would fail the pack gate, or quietly
# load the host's libssl.so.3), and nothing else but glibc's libraries.
_runpath="$(readelf -d "${CVC_INSTALL_DIR}/bin/socat1" | sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p')"
# shellcheck disable=SC2016  # the literal $ORIGIN
if [[ "${_runpath}" != '$ORIGIN/../lib' ]]; then
    echo "error: bin/socat1 has run path '${_runpath}', expected \$ORIGIN/../lib" >&2
    exit 1
fi
_needed="$(readelf -d "${CVC_INSTALL_DIR}/bin/socat1" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p')"
for _lib in libssl.so.3 libcrypto.so.3; do
    grep -q -x -F "${_lib}" <<<"${_needed}" || { echo "error: bin/socat1 does not link ${_lib}" >&2; exit 1; }
done
for _n in ${_needed}; do
    case "${_n}" in
        libssl.so.3|libcrypto.so.3|libc.so.6|libm.so.6|libutil.so.1|libresolv.so.2|librt.so.1|libdl.so.2|libpthread.so.0) ;;
        *) echo "error: bin/socat1 needs ${_n}" >&2; exit 1 ;;
    esac
done
echo "socat: bin/socat1 links ${_needed//$'\n'/ } with run path ${_runpath}"
