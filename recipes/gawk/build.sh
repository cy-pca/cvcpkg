#!/usr/bin/env bash
# recipes/gawk/build.sh — build GNU Awk 5.4.2 (autotools), minimal and
# relocatable.
#
# The release tarball ships a generated ./configure and parser (awkgram.c,
# command.c), so neither autoreconf nor bison is needed.  Every optional
# dependency is switched off explicitly, so configure cannot link one it finds
# on the build host: gawk links only libc and libm.  relocatable-awkpath.patch
# makes the default AWKPATH and AWKLIBPATH follow the executable; see the
# notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

cd "${CVC_SOURCE_DIR}"
./configure --prefix="${CVC_INSTALL_DIR}" \
    --disable-dependency-tracking \
    --without-readline \
    --disable-mpfr \
    --without-mpfr \
    --disable-pma \
    --disable-nls \
    --enable-extensions
# Fail here, not on a node, if configure found something anyway.
for _undef in HAVE_LIBREADLINE HAVE_MPFR USE_PERSISTENT_MALLOC ENABLE_NLS; do
    if grep -q "^#define ${_undef} 1" config.h; then
        echo "error: configure enabled ${_undef}" >&2
        exit 1
    fi
done
grep -q '^#define DYNAMIC 1' config.h \
    || { echo "error: configure disabled dynamic extensions" >&2; exit 1; }

make -j "${CVC_JOBS}"
make install

P="${CVC_INSTALL_DIR}"
# bin/gawk-5.4.2 is a hard link to bin/gawk.  share/info holds the GFDL
# manuals, pm-gawk.1 documents the persistent memory this build leaves out.
# pwcat, grcat and the passwd/group libraries that run them have a libexec path
# compiled into their text (passwd.awk, group.awk: the build prefix;
# ns_passwd.awk: /usr/local), which an unpacked bundle does not have.
rm -f "${P}/bin/gawk-5.4.2" "${P}/share/man/man1/pm-gawk.1"
rm -rf "${P}/share/info" "${P}/libexec/awk"
rm -f "${P}/share/awk/passwd.awk" "${P}/share/awk/group.awk" "${P}/share/awk/ns_passwd.awk"
rmdir "${P}/libexec" 2>/dev/null || true

# Licence texts.  The recipe installs share/licenses/gawk itself, so cvcpkg
# leaves it alone: COPYING (GPLv3), plus the notices of the BSD-licensed files
# compiled into bin/gawk and lib/gawk/filefuncs.so, which only their sources'
# header comments carry.
_lic="${P}/share/licenses/gawk"
mkdir -p "${_lic}"
cp -p COPYING "${_lic}/COPYING"
sed -n '/^\/\//!q;p' support/minrx.c > "${_lic}/minrx.LICENSE"
sed -n '1,/\*\//p' support/charset.c > "${_lic}/charset.LICENSE"
sed -n '1,/\*\//p' support/random.c > "${_lic}/random.LICENSE"
sed -n '/^\/\*-/,/\*\//p' extension/gawkfts.c > "${_lic}/gawkfts.LICENSE"
for _f in minrx charset random gawkfts; do
    grep -q 'Redistribution and use in source and binary forms' "${_lic}/${_f}.LICENSE" \
        || { echo "error: no licence notice extracted for ${_f}" >&2; exit 1; }
done

# Upstream compiles with -g -O2 in both configs.  Release strips the debug
# information and keeps the symbol table, so a backtrace still names
# functions; Debug keeps it, for gdb.  Fail if a binary came out otherwise.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1 ;;
    *)        _debug=0 ;;
esac
_elfs=("${P}/bin/gawk" "${P}"/lib/gawk/*.so)
for _b in "${_elfs[@]}"; do
    test -f "${_b}" || { echo "error: ${_b#"${P}/"} was not installed" >&2; exit 1; }
    (( _debug )) || "${STRIP:-strip}" --strip-debug "${_b}"
    if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
    if (( _has != _debug )); then
        echo "error: ${_b#"${P}/"} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
        exit 1
    fi
done

# The patched lookup must be in the binary, and nothing shipped may name the
# build prefix except bin/gawk's compiled-in fallback defaults.
for _s in '%s/share/awk' '%s/lib/gawk'; do
    if ! grep -q -a -F -- "${_s}" "${P}/bin/gawk"; then
        echo "error: bin/gawk does not resolve AWKPATH/AWKLIBPATH from its own prefix" >&2
        exit 1
    fi
done
_named="$(grep -r -l -a -F -- "${P}" "${P}" | grep -v -x -F -- "${P}/bin/gawk" || true)"
if [[ -n "${_named}" ]]; then
    echo "error: these files name the build prefix ${P}:" >&2
    echo "${_named}" >&2
    exit 1
fi
