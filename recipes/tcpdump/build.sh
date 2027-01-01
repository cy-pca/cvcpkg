#!/usr/bin/env bash
# recipes/tcpdump/build.sh — build tcpdump 4.99.7 (autotools) for Linux against
# the prefix's libpcap, without libcrypto, libsmi or libcap-ng: bin/tcpdump and
# its man page.
#
# The release tarball ships a generated ./configure.  It takes libpcap from
# pkg-config (libpcap.pc), else pcap-config, else a libpcap build tree next to
# the source, and links libcrypto, libsmi and libcap-ng whenever the build host
# has them.  So pkg-config is pointed at the deps prefix alone, the local-tree
# search is off, and every optional library is named off; the result is checked
# after the build.  See the notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"    # CC, CVC_BUILD_TYPE, cvc_make_origin_rpath

: "${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set (the prefix holding libpcap)}"
_build_prefix="${CVC_BUILD_PREFIX:-${CVC_DEPS_PREFIX}}"
export PATH="${_build_prefix}/bin:${CVC_DEPS_PREFIX}/bin:${PATH}"

_pc_dir="${CVC_DEPS_PREFIX}/lib/pkgconfig"
if [[ ! -f "${_pc_dir}/libpcap.pc" || ! -f "${CVC_DEPS_PREFIX}/include/pcap/pcap.h" ]]; then
    echo "error: no libpcap in ${CVC_DEPS_PREFIX} (lib/pkgconfig/libpcap.pc, include/pcap/pcap.h); libpcap is a runtime dependency" >&2
    exit 1
fi

# pkg-config is a build dependency: use that one, and let it see only the deps
# prefix's modules, so neither a host libpcap.pc nor the host's libcrypto.pc
# (Ubuntu's libssl-dev) can be picked up.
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

# Release builds -O2 with no debug information; Debug -O0 -g, for gdb.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _opt="-O0 -g" ;;
    *)        _debug=0; _opt="-O2" ;;
esac
export CFLAGS="${_opt}${CFLAGS:+ ${CFLAGS}}"
# tcpdump finds libpcap.so.1 through $ORIGIN/../lib wherever the prefix is
# unpacked (/usr/local, /opt/cvc, ...).  The flag goes through make, so it is
# spelled for make (cvc_make_origin_rpath).  libpcap.pc hands out no -rpath of
# its own (the libpcap recipe drops upstream's).
_origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
export LDFLAGS="${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

mkdir -p "${CVC_BUILD_DIR}"
cd "${CVC_BUILD_DIR}"
# --disable-local-libpcap: do not link a libpcap build tree found beside the
#   source (../libpcap*), only the one pkg-config names.
# --without-crypto: no libcrypto, so no ESP (and ISAKMP) decryption (-E) and no
#   TCP-MD5, RSVP or IS-IS signature check (-M); nothing else needs it.
# --without-smi: no libsmi (SNMP MIBs loaded at run time, -m).
# --without-cap-ng: no libcap-ng (with it, tcpdump drops its Linux capabilities
#   once the device is open); -Z still drops root with setuid/setgid.
# --without-sandbox-capsicum: FreeBSD only; named so it is never probed.
# No --with-user/--with-chroot: tcpdump runs as whoever starts it (pass -Z USER
# to drop privileges), since a container has no "tcpdump" account.
"${CVC_SOURCE_DIR}/configure" \
    --prefix="${CVC_INSTALL_DIR}" \
    --disable-local-libpcap \
    --without-crypto \
    --without-smi \
    --without-cap-ng \
    --without-sandbox-capsicum \
    --disable-smb

# configure must have taken the deps prefix's libpcap through pkg-config, and
# none of the optional libraries.
_cfg_libs="$(sed -n 's/^LIBS = //p' Makefile)"
_cfg_incls="$(sed -n 's/^INCLS = //p' Makefile)"
case " ${_cfg_libs} " in
    *" -lpcap "*) ;;
    *) echo "error: configure did not link -lpcap (LIBS = ${_cfg_libs})" >&2; exit 1 ;;
esac
for _w in ${_cfg_libs}; do
    case "${_w}" in
        -lcrypto|-lssl|-lsmi|-lcap-ng|-l*bsd*)
            echo "error: configure linked ${_w} (LIBS = ${_cfg_libs})" >&2; exit 1 ;;
    esac
done
case " ${_cfg_incls} ${_cfg_libs} " in
    *"${CVC_DEPS_PREFIX}"*) ;;
    *) echo "error: configure's libpcap flags do not name ${CVC_DEPS_PREFIX} (INCLS = ${_cfg_incls}; LIBS = ${_cfg_libs})" >&2; exit 1 ;;
esac
for _feature in HAVE_LIBCRYPTO USE_LIBSMI HAVE_LIBCAP_NG HAVE_CAP_NG_H HAVE_CAPSICUM ENABLE_SMB \
                WITH_USER WITH_CHROOT; do
    if grep -q -E "^#define ${_feature}( |$)" config.h; then
        echo "error: config.h defines ${_feature}" >&2
        exit 1
    fi
done
# configure probes libpcap's API by linking against it, and quietly builds a
# tcpdump without -Q, --immediate-mode, -j or --time-stamp-precision when a
# probe fails to link.  libpcap 1.11 has all of them.
for _feature in HAVE_PCAP_CREATE HAVE_PCAP_SET_TSTAMP_TYPE HAVE_PCAP_SET_TSTAMP_PRECISION \
                HAVE_PCAP_SET_IMMEDIATE_MODE HAVE_PCAP_SETDIRECTION HAVE_PCAP_FINDALLDEVS \
                HAVE_PCAP_DUMP_FTELL64 HAVE_PCAP_LIB_VERSION HAVE_PCAP_DATALINK_NAME_TO_VAL; do
    if ! grep -q -E "^#define ${_feature} 1$" config.h; then
        echo "error: configure found no ${_feature#HAVE_} in ${CVC_DEPS_PREFIX}'s libpcap (config.h)" >&2
        exit 1
    fi
done

make -j "${CVC_JOBS}"
make install

# make install puts a second full copy of the program at bin/tcpdump.4.99.7;
# nothing runs it by that name (Debian, Ubuntu and Fedora drop it too).
_b="${CVC_INSTALL_DIR}/bin/tcpdump"
[[ -f "${_b}" && ! -L "${_b}" ]] || { echo "error: bin/tcpdump was not installed" >&2; exit 1; }
rm -f "${CVC_INSTALL_DIR}/bin/tcpdump.${CVC_VERSION:-4.99.7}" "${CVC_INSTALL_DIR}"/bin/tcpdump.4.*

# Release: no debug information, whatever CFLAGS came from the environment
# (symbols kept, so a backtrace still names functions).  Debug keeps it.  Fail
# here if the program came out otherwise.
(( _debug )) || "${STRIP:-strip}" --strip-debug "${_b}"
if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
if (( _has != _debug )); then
    echo "error: bin/tcpdump $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
    exit 1
fi

# Fail here, not in a container, if the run path or the libraries are wrong:
# tcpdump must load the prefix's libpcap.so.1 through $ORIGIN/../lib (a
# make-mangled "RIGIN" or the deps prefix would fail the pack gate), and nothing
# else but glibc's libraries.  A static bundle links libpcap.a and needs no
# libpcap.so at all.
_dyn="$(readelf -d "${_b}")"
_needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${_dyn}")"
_runpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${_dyn}")"
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    if grep -q '^libpcap\.' <<<"${_needed}"; then
        echo "error: bin/tcpdump (static link) needs a shared libpcap" >&2
        exit 1
    fi
else
    grep -q -x -F libpcap.so.1 <<<"${_needed}" || { echo "error: bin/tcpdump does not link libpcap.so.1" >&2; exit 1; }
    # shellcheck disable=SC2016  # the literal $ORIGIN
    if [[ "${_runpath}" != '$ORIGIN/../lib' ]]; then
        echo "error: bin/tcpdump has run path '${_runpath}', expected \$ORIGIN/../lib" >&2
        exit 1
    fi
fi
for _n in ${_needed}; do
    case "${_n}" in
        libpcap.so.1|libc.so.6|libm.so.6|libresolv.so.2|librt.so.1|libdl.so.2|libpthread.so.0|ld-linux*.so.*) ;;
        *) echo "error: bin/tcpdump needs ${_n}" >&2; exit 1 ;;
    esac
done
echo "tcpdump: bin/tcpdump links ${_needed//$'\n'/ } with run path '${_runpath}'"
