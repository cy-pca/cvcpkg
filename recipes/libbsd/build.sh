#!/usr/bin/env bash
# recipes/libbsd/build.sh — build libbsd 0.12.2 (autotools) against cvcpkg's libmd
# and check it.
#
# The release tarball ships a generated ./configure, so no autoreconf is needed.
# libbsd needs libmd (a runtime dependency) for its MD5 functions: configure finds
# -lmd, libbsd.so.0 links it, and lib/libbsd.so is installed as a GNU ld script,
# GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0)), so a consumer calling MD5*()
# links libmd directly instead of libbsd's deprecated wrappers.  The build runs
# out of tree in CVC_BUILD_DIR, runs upstream's test suite (make check) against
# the deps prefix's libmd, then installs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

_libmd="${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set}"
if [[ ! -f "${_libmd}/include/md5.h" ]] || ! compgen -G "${_libmd}/lib/libmd.*" >/dev/null; then
    echo "error: libmd is not in the deps prefix (${_libmd}); it is a depends.runtime of this recipe" >&2
    exit 1
fi

# libmd's headers go on the system include path (C_INCLUDE_PATH), after the
# -isystem include/bsd/ overlay libbsd compiles itself and its header tests
# with, as /usr/include is on a distribution: include/bsd/md5.h does
# #include_next <md5.h>.  -I would come first, and the header tests
# (test/headers-*.sh) replace CPPFLAGS with their own.  -L finds libmd.so.
export C_INCLUDE_PATH="${_libmd}/include${C_INCLUDE_PATH:+:${C_INCLUDE_PATH}}"

# Release: -O2 and no debug information; Debug: -O0 -g.  -fPIC for the static
# build too, so lib/libbsd.a can be linked into a shared library.  Any CFLAGS
# from the environment come last.  (Setting CFLAGS also drops upstream's
# warning flags, which only a CFLAGS-less configure adds.)
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _opt="-O0 -g" ;;
    *)        _debug=0; _opt="-O2" ;;
esac
export CFLAGS="${_opt} -fPIC${CFLAGS:+ ${CFLAGS}}"
# libbsd.so.0 needs libmd.so.0, which cvcpkg installs beside it in lib/: a
# $ORIGIN RUNPATH finds it there, wherever the prefix is unpacked.  Spelled for
# make (see recipes/_common/rewrite-install-paths.sh).
_origin_rpath="$(cvc_make_origin_rpath)"    # assigned alone so a missing helper stops the build
export LDFLAGS="-L${_libmd}/lib ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

_link=(--enable-shared --disable-static)
[[ "${CVC_LINK:-shared}" == "static" ]] && _link=(--disable-shared --enable-static)

mkdir -p "${CVC_BUILD_DIR}"
cd "${CVC_BUILD_DIR}"
"${CVC_SOURCE_DIR}/configure" --prefix="${CVC_INSTALL_DIR}" \
    --disable-dependency-tracking \
    "${_link[@]}"

# MD5 must come from libmd, linked (transparent libmd), not from libc or nowhere.
if ! grep -q '^#define LIBBSD_ABI_MD5 1$' config.h \
    || ! grep -q '^MD5_LIBS = *-lmd *$' src/Makefile; then
    echo "error: configure did not take libmd for the MD5 functions" >&2
    grep -n 'LIBBSD_ABI_MD5\|TRANSPARENT' config.h >&2 || true
    grep -n '^MD5_LIBS' src/Makefile >&2 || true
    exit 1
fi

make -j "${CVC_JOBS}"
# The test programs load libbsd from the build tree (libtool's wrappers put
# src/.libs on LD_LIBRARY_PATH); libmd.so.0 must come from the deps prefix, not
# from a libmd0 the build host may have in /usr/lib.
LD_LIBRARY_PATH="${_libmd}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" \
    make -j "${CVC_JOBS}" check
make install

# libtool archives name the temporary install dir, which is gone once the bundle
# is unpacked elsewhere; libbsd.pc (rewritten below to ${pcfiledir}) carries the
# link information.
find "${CVC_INSTALL_DIR}" -name '*.la' -delete

L="${CVC_INSTALL_DIR}/lib"
# lib/libbsd.so is the ld script upstream's install-exec-hook writes:
#   GROUP(<libdir>/libbsd.so.0.12.2 AS_NEEDED(-lmd))
# with <libdir> this build's temporary install dir, which is gone once the
# bundle is unpacked.  It becomes
#   GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0))
# GNU ld (gold and lld too) looks a bare file name up in the script's own
# directory first, where cvcpkg installs libmd.so.0 beside libbsd, so both
# follow the prefix wherever it goes.  -lmd would be looked up only on the library search
# path: a consumer that links lib/libbsd.so by its full path with no -L, as
# Meson's dependency('libbsd') does, would get "cannot find -lmd", or a host
# libmd-dev's libmd.so.  AS_NEEDED still holds for a file name: a consumer
# that calls no MD5 function does not need libmd.so.0.  A static build gets
# the same hook with no shared library to name (GROUP(<libdir>/
# AS_NEEDED(-lmd))): that script would shadow libbsd.a for every -lbsd, so it
# goes.
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    if [[ -e "${L}/libbsd.so" ]] && ! readelf -h "${L}/libbsd.so" >/dev/null 2>&1; then
        rm -f "${L}/libbsd.so"
    fi
    _left="$(find "${L}" -maxdepth 1 -name 'libbsd*.so*' -print)"
    if [[ -n "${_left}" ]]; then
        echo "error: a static build installed shared objects: ${_left}" >&2
        exit 1
    fi
else
    _real="$(basename "$(readlink -f "${L}/libbsd.so.0")")"
    if [[ "${_real}" != "libbsd.so.0.12.2" ]]; then
        echo "error: lib/libbsd.so.0 is ${_real}, not libbsd.so.0.12.2" >&2
        exit 1
    fi
    if ! grep -q -F "GROUP(${L}/${_real} AS_NEEDED(-lmd))" "${L}/libbsd.so"; then
        echo "error: lib/libbsd.so is not the ld script expected:" >&2
        cat "${L}/libbsd.so" >&2
        exit 1
    fi
    sed -i.orig -e "s|GROUP(${L}/${_real} AS_NEEDED(-lmd))|GROUP(${_real} AS_NEEDED(libmd.so.0))|" "${L}/libbsd.so"
    rm -f "${L}/libbsd.so.orig"
    if ! grep -q -x -F "GROUP(${_real} AS_NEEDED(libmd.so.0))" "${L}/libbsd.so" \
        || grep -q -F -e "${CVC_INSTALL_DIR}" -e "${CVC_DEPS_PREFIX}" -e '-lmd' "${L}/libbsd.so"; then
        echo "error: lib/libbsd.so was not rewritten to GROUP(${_real} AS_NEEDED(libmd.so.0)):" >&2
        cat "${L}/libbsd.so" >&2
        exit 1
    fi
fi

# libbsd-overlay.pc gives -isystem <includedir>/bsd, whose md5.h does
# #include_next <md5.h>: on a distribution the next directory is /usr/include,
# where libmd-dev puts md5.h, but in a cvcpkg prefix libmd's headers are in
# <includedir>, which is on no search path after include/bsd.  So a consumer of
# the overlay alone would get "md5.h: No such file or directory" (or a host
# libmd-dev's header).  <includedir> goes after the overlay as a system
# directory too, the place /usr/include has on a distribution.  (A consumer
# that also gets -I<includedir> from another .pc file is unaffected: GCC
# ignores -I for a directory also given with -isystem.)
_ovl="${L}/pkgconfig/libbsd-overlay.pc"
# ${includedir} is pkg-config's variable, not the shell's.
# shellcheck disable=SC2016
_up='Cflags: -isystem ${includedir}/bsd -DLIBBSD_OVERLAY'
# shellcheck disable=SC2016
_ours='Cflags: -isystem ${includedir}/bsd -isystem ${includedir} -DLIBBSD_OVERLAY'
if [[ "$(grep '^Cflags:' "${_ovl}")" != "${_up}" ]]; then
    echo "error: lib/pkgconfig/libbsd-overlay.pc does not have the Cflags expected:" >&2
    cat "${_ovl}" >&2
    exit 1
fi
sed -i.orig -e "s|^Cflags:.*\$|${_ours}|" "${_ovl}"
rm -f "${_ovl}.orig"
if [[ "$(grep '^Cflags:' "${_ovl}")" != "${_ours}" ]]; then
    echo "error: could not rewrite libbsd-overlay.pc's Cflags:" >&2
    cat "${_ovl}" >&2
    exit 1
fi

cvc_rewrite_install_paths

# Fail here, not in a consumer, if the library came out otherwise than the
# config asks for: debug information only in Debug, and (shared) the soname
# everything links against, linking libmd.so.0.  readelf's output is read from
# a variable: with pipefail, `readelf | grep -q` fails when grep stops early
# (readelf -S on an archive prints every member's sections).
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _lib="${L}/libbsd.a"
else
    _lib="$(readlink -f "${L}/libbsd.so.0")"
fi
test -f "${_lib}" || { echo "error: ${_lib#"${CVC_INSTALL_DIR}"/} not installed" >&2; exit 1; }
if [[ "${CVC_LINK:-shared}" != "static" ]]; then
    _dyn="$(readelf -d "${_lib}")"
    _soname="$(sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p' <<<"${_dyn}")"
    if [[ "${_soname}" != "libbsd.so.0" ]]; then
        echo "error: lib/libbsd.so.0 has soname '${_soname}', not libbsd.so.0" >&2
        exit 1
    fi
    if ! grep -q '(NEEDED).*\[libmd\.so\.0\]' <<<"${_dyn}"; then
        echo "error: lib/libbsd.so.0 does not link libmd.so.0" >&2
        exit 1
    fi
fi
_sections="$(readelf -S "${_lib}")"
if grep -q '\.debug_info' <<<"${_sections}"; then _has=1; else _has=0; fi
if (( _has != _debug )); then
    echo "error: ${_lib#"${CVC_INSTALL_DIR}"/} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
    exit 1
fi

echo "libbsd: installed $(basename "${_lib}") into ${CVC_INSTALL_DIR}"
