#!/usr/bin/env bash
# recipes/libmd/build.sh — build libmd 1.3.0 (autotools) and check it.
#
# The release tarball ships a generated ./configure, so no autoreconf is
# needed.  libmd has no dependencies beyond libc.  The build runs out of
# tree in CVC_BUILD_DIR, runs upstream's own known-answer tests (make check:
# MD2, MD4, MD5, RIPEMD-160, SHA-1, SHA-2, SHA-3 and SHAKE), then installs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

# Release: -O2 and no debug information; Debug: -O0 -g.  -fPIC for the
# static build too, so lib/libmd.a can be linked into a shared library
# (libbsd's, for one).  Any CFLAGS from the environment come last.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _opt="-O0 -g" ;;
    *)        _debug=0; _opt="-O2" ;;
esac
export CFLAGS="${_opt} -fPIC${CFLAGS:+ ${CFLAGS}}"
# libmd.so needs only libc, but a $ORIGIN RUNPATH keeps it from ever reaching
# past the prefix if that changes.  Spelled for make (see
# recipes/_common/rewrite-install-paths.sh).
_origin_rpath="$(cvc_make_origin_rpath)"    # assigned alone so a missing helper stops the build
export LDFLAGS="${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

_link=(--enable-shared --disable-static)
[[ "${CVC_LINK:-shared}" == "static" ]] && _link=(--disable-shared --enable-static)

mkdir -p "${CVC_BUILD_DIR}"
cd "${CVC_BUILD_DIR}"
"${CVC_SOURCE_DIR}/configure" --prefix="${CVC_INSTALL_DIR}" \
    --disable-dependency-tracking \
    "${_link[@]}"
make -j "${CVC_JOBS}"
make -j "${CVC_JOBS}" check
make install

# libtool archives name the temporary install dir, which is gone once the
# bundle is unpacked elsewhere; libmd.pc (rewritten below to ${pcfiledir})
# carries the link information.
find "${CVC_INSTALL_DIR}" -name '*.la' -delete

cvc_rewrite_install_paths

# Fail here, not in a consumer, if the library came out otherwise than the
# config asks for: debug information only in Debug, and (shared) the soname
# libbsd and everything else links against.  readelf's output is read from a
# variable: with pipefail, `readelf | grep -q` fails when grep stops early
# (readelf -S on an archive prints every member's sections).
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _lib="${CVC_INSTALL_DIR}/lib/libmd.a"
else
    _lib="$(readlink -f "${CVC_INSTALL_DIR}/lib/libmd.so")"
fi
test -f "${_lib}" || { echo "error: ${_lib#"${CVC_INSTALL_DIR}"/} not installed" >&2; exit 1; }
if [[ "${CVC_LINK:-shared}" != "static" ]]; then
    _soname="$(readelf -d "${_lib}" | sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p')"
    if [[ "${_soname}" != "libmd.so.0" ]]; then
        echo "error: lib/libmd.so has soname '${_soname}', not libmd.so.0" >&2
        exit 1
    fi
fi
_sections="$(readelf -S "${_lib}")"
if grep -q '\.debug_info' <<<"${_sections}"; then _has=1; else _has=0; fi
if (( _has != _debug )); then
    echo "error: ${_lib#"${CVC_INSTALL_DIR}"/} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
    exit 1
fi

echo "libmd: installed $(basename "${_lib}") into ${CVC_INSTALL_DIR}"
