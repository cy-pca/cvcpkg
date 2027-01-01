#!/usr/bin/env bash
# recipes/netcat-openbsd/build.sh — build OpenBSD's nc 1.239 with Debian's
# 1.239-1 patch series, for Linux, against the prefix's libbsd: bin/nc (and
# bin/netcat, a link to it) and its man page.
#
# cvcpkg has already applied the series (recipe.yaml's patches, in
# debian-patches/series order) to this copy of netcat-openbsd-src's tree.  The
# patched Makefile is Debian's plain GNU make file: it compiles netcat.c,
# atomicio.c and socks.c and links them with `pkg-config --libs libbsd`
# -lresolv.  The compile and link flags are given on make's command line, as
# debian/rules does; nothing is configured.  See the notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"    # CC, CVC_BUILD_TYPE, cvc_make_origin_rpath

: "${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set (the prefix holding libbsd)}"
_build_prefix="${CVC_BUILD_PREFIX:-${CVC_DEPS_PREFIX}}"

# The series must be applied whole and in order: recipe.yaml lists each file of
# debian-patches/series, in its order, and nothing else.  (Debian's series file
# is copied unchanged, so a refresh from a newer debian.tar.xz shows up here if
# recipe.yaml is not updated with it.)
_series="$(grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' "${SCRIPT_DIR}/debian-patches/series")"
_listed="$(sed -n 's|^[[:space:]]*-[[:space:]]*debian-patches/\([^[:space:]#]*\)[[:space:]]*$|\1|p' "${SCRIPT_DIR}/recipe.yaml")"
if [[ "${_series}" != "${_listed}" ]]; then
    echo "error: recipe.yaml's patches are not debian-patches/series, in order" >&2
    diff <(echo "${_series}") <(echo "${_listed}") >&2 || true
    exit 1
fi

cd "${CVC_SOURCE_DIR}"
# The patched tree, not upstream's: port-to-linux-with-libbsd.patch writes the
# Makefile's link line, the <bsd/...> includes and nc -h's Debian patchlevel
# line.
if ! grep -q 'PKG_CONFIG) --libs libbsd' Makefile \
    || ! grep -q '^#include <bsd/string.h>$' netcat.c \
    || ! grep -q 'Debian patchlevel' netcat.c; then
    echo "error: ${CVC_SOURCE_DIR} does not have Debian's patches applied" >&2
    exit 1
fi

_pc_dir="${CVC_DEPS_PREFIX}/lib/pkgconfig"
if [[ ! -f "${_pc_dir}/libbsd.pc" || ! -f "${CVC_DEPS_PREFIX}/include/bsd/string.h" ]]; then
    echo "error: no libbsd in ${CVC_DEPS_PREFIX} (lib/pkgconfig/libbsd.pc, include/bsd/string.h); libbsd is a runtime dependency" >&2
    exit 1
fi

# pkg-config is a build dependency: use that one, and let it see only the deps
# prefix's modules, so a libbsd-dev on the build host (/usr/lib/*/pkgconfig)
# cannot be picked up.
_pkgconf=""
for _d in "${_build_prefix}" "${CVC_DEPS_PREFIX}"; do
    if [[ -x "${_d}/bin/pkg-config" ]]; then _pkgconf="${_d}/bin/pkg-config"; break; fi
done
if [[ -z "${_pkgconf}" ]]; then
    echo "error: pkg-config is not in the build prefix (${_build_prefix}/bin); it is a depends.build of this recipe" >&2
    exit 1
fi
export PKG_CONFIG="${_pkgconf}"
export PKG_CONFIG_LIBDIR="${_pc_dir}"
unset PKG_CONFIG_PATH PKG_CONFIG_SYSROOT_DIR

# Release builds -O2 with no debug information and _FORTIFY_SOURCE (3 where the
# compiler can, glibc falls back to 2 under GCC 11); Debug -O0 -g, for gdb
# (_FORTIFY_SOURCE needs optimisation).  Both get the hardening Debian builds
# nc with (dpkg-buildflags hardening=+all): stack protector, stack clash
# protection, format-string errors, a PIE, and full RELRO with immediate
# binding.  DEBIAN_VERSION is what nc -h prints as the Debian patchlevel: the
# series is exactly Debian's 1.239-1.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _opt="-O0 -g" ;;
    *)        _debug=0; _opt="-O2 -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=3" ;;
esac
_bsd_cflags="$("${PKG_CONFIG}" --cflags libbsd)"
_cflags="${_opt} -fPIE -fstack-protector-strong -fstack-clash-protection -Wformat -Werror=format-security"
_cflags+=" -DDEBIAN_VERSION=\\\"1.239-1\\\" ${_bsd_cflags}${CFLAGS:+ ${CFLAGS}}"
# netcat.c names IPTOS_DSCP_VA (DSCP 44, Voice-Admit, RFC 5865), which <netinet/ip.h> has only from glibc
# 2.38: the builders' 2.35 failed at netcat.c:2134. Where the header lacks it, define it with glibc's value.
if ! printf '#include <netinet/ip.h>\nint x = IPTOS_DSCP_VA;\n' | "${CC}" -x c -c -o /dev/null - 2>/dev/null; then
    _cflags+=" -DIPTOS_DSCP_VA=0xb0"
fi

# nc finds libbsd.so.0 through $ORIGIN/../lib wherever the prefix is unpacked
# (/usr/local, /opt/cvc, ...); libbsd.so.0 finds libmd.so.0 beside itself.  The
# flag goes through make's command line, so it is spelled for make
# (cvc_make_origin_rpath).  --as-needed keeps libmd, which libbsd's ld script
# offers AS_NEEDED and nc does not call, and anything else unused out of NEEDED.
_origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
_ldflags="-pie -Wl,-z,relro -Wl,-z,now -Wl,--as-needed ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

# Shared: -lbsd from libbsd.pc (the ld script lib/libbsd.so).  Static: the deps
# prefix holds libbsd.a and libmd.a only, and --static adds libbsd.pc's
# Libs.private (-lmd).  -lresolv is glibc's (b64_ntop, for the HTTP proxy's
# Proxy-Authorization header).
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _libs="$("${PKG_CONFIG}" --static --libs libbsd) -lresolv"
else
    _libs="$("${PKG_CONFIG}" --libs libbsd) -lresolv"
fi
# libbsd.pc is relative to ${pcfiledir}: its -L is <deps>/lib/pkgconfig/../../lib.
_libdir_ok=0
for _w in ${_libs}; do
    if [[ "${_w}" == -L* ]] && [[ "$(readlink -f "${_w#-L}")" == "$(readlink -f "${CVC_DEPS_PREFIX}/lib")" ]]; then
        _libdir_ok=1
    fi
done
if (( ! _libdir_ok )); then
    echo "error: libbsd's flags do not name ${CVC_DEPS_PREFIX}/lib (${_libs})" >&2
    exit 1
fi

make -j "${CVC_JOBS}" CC="${CC}" CFLAGS="${_cflags}" LDFLAGS="${_ldflags}" LIBS="${_libs}" nc

mkdir -p "${CVC_INSTALL_DIR}/bin" "${CVC_INSTALL_DIR}/share/man/man1"
install -m 0755 nc "${CVC_INSTALL_DIR}/bin/nc"
# Debian installs nc.openbsd and points nc and netcat at it through
# update-alternatives; here nc is the program and netcat a relative link to it.
ln -sfn nc "${CVC_INSTALL_DIR}/bin/netcat"
install -m 0644 nc.1 "${CVC_INSTALL_DIR}/share/man/man1/nc.1"
ln -sfn nc.1 "${CVC_INSTALL_DIR}/share/man/man1/netcat.1"

# The licence texts are the source files' own headers (the tree has no
# LICENSE or COPYING file): BSD-3-Clause in netcat.c and nc.1, BSD-2-Clause in
# atomicio.[ch] and socks.c.  Each file's first comment block, as upstream
# wrote it.  Debian's patches are compiled into nc too, and carry no notice of
# their own: their copyright holders are in debian/copyright's "Files:
# debian/*" stanza (BSD-3-Clause), so that file follows, whole and unchanged,
# as Debian's binary package ships it (/usr/share/doc/netcat-openbsd/copyright).
# debian-copyright is debian/copyright of netcat-openbsd_1.239-1.debian.tar.xz
# (the tarball debian-patches/ comes from), sha256
# 8b7e7722da3843b969be6b44a4fe38596b3c8b89ba68f617c580e7c19a1789d8.
_lic="${CVC_INSTALL_DIR}/share/licenses/${CVC_COMPONENT:-netcat-openbsd}"
mkdir -p "${_lic}"
{
    echo "netcat-openbsd ${CVC_VERSION:-1.239}: OpenBSD's src/usr.bin/nc with Debian's 1.239-1 patches."
    echo "The copyright and licence notices of its source files follow, as they"
    echo "appear at the top of each file.  Debian's patches (debian/*), compiled"
    echo "in as well, are BSD-3-Clause; their copyright holders and licence"
    echo "texts are in Debian's debian/copyright, which follows them."
    for _f in netcat.c atomicio.c atomicio.h socks.c; do
        printf '\n==> %s <==\n' "${_f}"
        sed -n '1,/\*\//p' "${_f}"
    done
    printf '\n==> nc.1 <==\n'
    sed -n '/^\.\\"/!q;p' nc.1    # the leading .\" comment lines
    printf '\n==> debian/copyright (netcat-openbsd 1.239-1) <==\n'
    cat "${SCRIPT_DIR}/debian-copyright"
} > "${_lic}/COPYRIGHT"
for _want in 'Eric Jackson' 'Damien Miller' 'Niklas Hallqvist' 'David Sacerdote' \
             'The name of the author may not be used to endorse' \
             'Files: debian/*' 'Decklin Foster' 'Soren Hansen' 'Aron Xu' 'Guilhem Moulin'; do
    grep -q -F "${_want}" "${_lic}/COPYRIGHT" \
        || { echo "error: share/licenses/.../COPYRIGHT lacks '${_want}'" >&2; exit 1; }
done

_b="${CVC_INSTALL_DIR}/bin/nc"
# Release: no debug information, whatever CFLAGS came from the environment
# (symbols kept, so a backtrace still names functions).  Debug keeps it.  Fail
# here if the program came out otherwise.
(( _debug )) || "${STRIP:-strip}" --strip-debug "${_b}"
if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
if (( _has != _debug )); then
    echo "error: bin/nc $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
    exit 1
fi

# Fail here, not in a container, if the run path or the libraries are wrong:
# nc must load the prefix's libbsd.so.0 through $ORIGIN/../lib (a make-mangled
# "RIGIN" or the deps prefix would fail the pack gate), and nothing else but
# glibc's libraries.  A static bundle links libbsd.a and libmd.a.  And it must
# be the PIE with full RELRO the flags ask for.
_dyn="$(readelf -d "${_b}")"
_needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${_dyn}")"
_runpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${_dyn}")"
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    if grep -q -e '^libbsd\.' -e '^libmd\.' <<<"${_needed}"; then
        echo "error: bin/nc (static link) needs a shared libbsd or libmd" >&2
        exit 1
    fi
else
    grep -q -x -F libbsd.so.0 <<<"${_needed}" || { echo "error: bin/nc does not link libbsd.so.0" >&2; exit 1; }
fi
# shellcheck disable=SC2016  # the literal $ORIGIN
if [[ "${_runpath}" != '$ORIGIN/../lib' ]]; then
    echo "error: bin/nc has run path '${_runpath}', expected \$ORIGIN/../lib" >&2
    exit 1
fi
for _n in ${_needed}; do
    case "${_n}" in
        libbsd.so.0|libc.so.6|libresolv.so.2|ld-linux*.so.*) ;;
        *) echo "error: bin/nc needs ${_n}" >&2; exit 1 ;;
    esac
done
grep -q '(FLAGS_1).*NOW.*PIE\|(FLAGS_1).*PIE.*NOW' <<<"${_dyn}" \
    || { echo "error: bin/nc is not a PIE with immediate binding (FLAGS_1)" >&2; exit 1; }
readelf -l "${_b}" | grep -q 'GNU_RELRO' || { echo "error: bin/nc has no RELRO segment" >&2; exit 1; }

# No build directory may be compiled into a Release nc (Debug's DWARF names
# the source tree, for gdb).
if (( ! _debug )); then
    _forbidden=()
    for _d in "${CVC_INSTALL_DIR}" "${CVC_SOURCE_DIR}" "${CVC_BUILD_DIR:-}" "${CVC_DEPS_PREFIX}" "${_build_prefix}"; do
        _d="${_d%/}"
        [[ -n "${_d}" ]] && _forbidden+=(-e "${_d}")
    done
    if grep -q -a -F ${_forbidden[@]+"${_forbidden[@]}"} "${_b}"; then
        echo "error: bin/nc names a build, install or deps directory" >&2
        exit 1
    fi
fi
echo "netcat-openbsd: bin/nc links ${_needed//$'\n'/ } with run path '${_runpath}'"
