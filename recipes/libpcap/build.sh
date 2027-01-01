#!/usr/bin/env bash
# recipes/libpcap/build.sh — build libpcap 1.11.1 (autotools) for Linux:
# lib/libpcap.so.1, its headers, bin/pcap-config and lib/pkgconfig/libpcap.pc.
#
# The release tarball ships a generated ./configure, but the BPF filter
# grammar and scanner (grammar.y.in, scanner.l) are generated at build time,
# with the build prefix's bison and flex.  Every optional capture module is
# set explicitly, because configure otherwise links whatever the build host
# has: libdbus-1 (D-Bus), libibverbs (RDMA), libbluetooth, libnl-genl-3
# (802.11 monitor mode), netmap, Endace DAG and Myricom SNF.  See the notes
# in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

_build_prefix="${CVC_BUILD_PREFIX:-${CVC_DEPS_PREFIX}}"
export PATH="${_build_prefix}/bin:${CVC_DEPS_PREFIX}/bin:${PATH}"

# flex and bison are build dependencies: name them, so configure never takes a
# copy the build host happens to have.  configure takes flex from LEX; it
# empties BISON_BYACC before its search, so bison goes in as the search's
# cache variable.  bison runs m4 from PATH.
_tool() {
    local d
    for d in "${_build_prefix}" "${CVC_DEPS_PREFIX}"; do
        if [[ -x "${d}/bin/$1" ]]; then
            printf '%s' "${d}/bin/$1"
            return 0
        fi
    done
    echo "error: $1 is not in the build prefix (${_build_prefix}/bin); it is a depends.build of this recipe" >&2
    return 1
}
_flex="$(_tool flex)"
_bison="$(_tool bison)"
_tool m4 >/dev/null

# Upstream's default CFLAGS are -g -O2 in both configs.  Release builds
# without debug information, Debug with it and unoptimized; build.sh fails
# below if the library came out otherwise.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1; _cflags="-O0 -g" ;;
    *)        _debug=0; _cflags="-O2" ;;
esac
export CFLAGS="${_cflags}${CFLAGS:+ ${CFLAGS}}"

# A shared build installs only the shared library, a static one only
# libpcap.a (upstream's install target always installs libpcap.a as well).
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _link=(--disable-shared)
else
    _link=(--enable-shared)
fi

mkdir -p "${CVC_BUILD_DIR}"
cd "${CVC_BUILD_DIR}"
# --with-pcap=linux: PF_PACKET capture (TPACKET_V3), with the "any" device.
# usbmon and netfilter (NFLOG/NFQUEUE) need only the kernel headers and stay
# in; usbmon is named so a host without its header fails instead of quietly
# dropping it.  Off: D-Bus, RDMA, Bluetooth, netmap, DAG, SNF, libnl (so no
# 802.11 monitor mode on mac80211 devices), and rpcap remote capture (the
# default, which would also pull in OpenSSL).
"${CVC_SOURCE_DIR}/configure" \
    --prefix="${CVC_INSTALL_DIR}" \
    --with-pcap=linux \
    "${_link[@]}" \
    --enable-usb \
    --enable-protochain \
    --disable-dbus \
    --disable-rdma \
    --disable-bluetooth \
    --disable-netmap \
    --disable-remote \
    --without-libnl \
    --without-dag \
    --without-snf \
    LEX="${_flex}" \
    ac_cv_prog_BISON_BYACC="${_bison}"
make -j "${CVC_JOBS}"
make install

L="${CVC_INSTALL_DIR}/lib"
if [[ "${CVC_LINK:-shared}" != "static" ]]; then
    rm -f "${L}/libpcap.a"
fi

# libpcap.pc's Libs and pcap-config --libs hand every consumer
# -Wl,-rpath,${libdir}: an absolute RUNPATH to wherever this prefix sat when
# the consumer was linked (a build job's deps prefix), which is not
# relocatable.  Drop it, as a system libpcap (prefix /usr) has none; a
# consumer gets $ORIGIN RUNPATHs from its own build and cvcpkg's pack.
sed -i.orig -e 's| -Wl,-rpath,${libdir}||g' "${L}/pkgconfig/libpcap.pc" "${CVC_INSTALL_DIR}/bin/pcap-config"
rm -f "${L}/pkgconfig/libpcap.pc.orig" "${CVC_INSTALL_DIR}/bin/pcap-config.orig"
for _f in "${L}/pkgconfig/libpcap.pc" "${CVC_INSTALL_DIR}/bin/pcap-config"; do
    if grep -q -F -e '-rpath' "${_f}"; then
        echo "error: ${_f#"${CVC_INSTALL_DIR}"/} still hands consumers an -rpath" >&2
        exit 1
    fi
done

# libpcap.pc and pcap-config name this build's install dir; anchor them to
# their own location instead (${pcfiledir}, $(dirname "$0")/..).
cvc_rewrite_install_paths

# Fail here, not on a node: the config's library must have (Debug) or lack
# (Release) debug information, and call itself libpcap.so.1.
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _lib="${L}/libpcap.a"
else
    _lib="${L}/libpcap.so.1.11.1"
    _soname="$(readelf -d "${_lib}" | sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p')"
    if [[ "${_soname}" != "libpcap.so.1" ]]; then
        echo "error: lib/libpcap.so.1.11.1 has SONAME '${_soname}', not libpcap.so.1" >&2
        exit 1
    fi
fi
if readelf -S -W "${_lib}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
if (( _has != _debug )); then
    echo "error: ${_lib#"${CVC_INSTALL_DIR}"/} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
    exit 1
fi
