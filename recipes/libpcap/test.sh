#!/usr/bin/env bash
# recipes/libpcap/test.sh — check the installed libpcap from a copy of the prefix
# moved somewhere else, so nothing can come from the directory it was built in:
#   - the headers, library, pcap-config, libpcap.pc and man pages are there, and the
#     shared library is libpcap.so.1.11.1 with SONAME libpcap.so.1;
#   - pcap-config and pkg-config name the moved copy, and hand consumers no -rpath;
#   - a consumer (check.c) built with each of them loads the moved copy's
#     libpcap.so.1 and passes: pcap savefile write and read-back, BPF filters,
#     pcapng, device list, and a live capture on lo where this user may capture
#     (see check.c);
#   - libpcap.so.1 needs only libc, has no RUNPATH, and carries the Linux, usbmon and
#     netfilter capture modules but not D-Bus, Bluetooth, RDMA or netmap.
# A static bundle (CVC_LINK=static) is checked the same way, linking libpcap.a.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=1.11.1
echo "-- libpcap test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) fail "this recipe builds for linux only, not ${CVC_PLATFORM}" ;;
esac

CHECK_C="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/check.c"
test -f "${CHECK_C}" || fail "check.c not beside test.sh"

for f in include/pcap.h include/pcap-bpf.h include/pcap-namedb.h include/pcap/pcap.h \
         include/pcap/bpf.h include/pcap/dlt.h include/pcap/namedb.h \
         lib/pkgconfig/libpcap.pc bin/pcap-config share/man/man1/pcap-config.1 \
         share/man/man3/pcap.3pcap share/man/man3/pcap_compile.3pcap \
         share/man/man5/pcap-savefile.5 share/man/man7/pcap-filter.7 \
         share/man/man7/pcap-linktype.7 share/man/man7/pcap-tstamp.7; do
    test -f "${P}/${f}" || fail "${f} missing"
done
ok "headers, pcap-config, libpcap.pc and man pages present"

if [[ -f "${P}/lib/libpcap.so.${VERSION}" ]]; then
    static=0
    [[ "$(readlink "${P}/lib/libpcap.so.1")" == "libpcap.so.${VERSION}" ]] \
        || fail "lib/libpcap.so.1 is not a link to libpcap.so.${VERSION}"
    [[ "$(readlink "${P}/lib/libpcap.so")" == "libpcap.so.1" ]] \
        || fail "lib/libpcap.so is not a link to libpcap.so.1"
    [[ ! -e "${P}/lib/libpcap.a" ]] || fail "a shared bundle ships lib/libpcap.a too"
    ok "lib/libpcap.so -> libpcap.so.1 -> libpcap.so.${VERSION}"
elif [[ -f "${P}/lib/libpcap.a" ]]; then
    static=1
    if compgen -G "${P}/lib/libpcap.so*" >/dev/null; then
        fail "a static bundle ships lib/libpcap.so*"
    fi
    ok "lib/libpcap.a (static bundle)"
else
    fail "neither lib/libpcap.so.${VERSION} nor lib/libpcap.a installed"
fi

# Nothing the consumer reads may name the build's install dir.
if grep -l -r -F -- "${P}" "${P}/bin" "${P}/lib/pkgconfig" >/dev/null 2>&1; then
    fail "$(grep -l -r -F -- "${P}" "${P}/bin" "${P}/lib/pkgconfig" | sed "s|^${P}/||" | tr '\n' ' ')name the build's install dir"
fi

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved" "${T}/w-pc" "${T}/w-config"
cp -Rp "${P}/." "${T}/moved/"
M="$(cd "${T}/moved" && pwd -P)"

# Every check below reads its text from a variable or a here-string: with pipefail,
# `cmd | grep -q` fails when grep stops reading early.
squeeze() { tr -s ' \t\n' '   ' <<<"$1" | sed 's/^ //; s/ $//'; }

# pcap-config, run from the moved copy.
v="$("${M}/bin/pcap-config" --version)" || fail "pcap-config --version"
[[ "${v}" == "${VERSION}" ]] || fail "pcap-config --version is '${v}', not ${VERSION}"
c="$(squeeze "$("${M}/bin/pcap-config" --cflags)")"
[[ "${c}" == "-I${M}/include" ]] || fail "pcap-config --cflags is '${c}', not -I${M}/include"
if (( static )); then
    cfg_libs="$(squeeze "$("${M}/bin/pcap-config" --static --libs)")"
    want="-L${M}/lib -lpcap"
    [[ "${cfg_libs}" == "${want}" || "${cfg_libs}" == "${want} "* ]] \
        || fail "pcap-config --static --libs is '${cfg_libs}'"
else
    cfg_libs="$(squeeze "$("${M}/bin/pcap-config" --libs)")"
    [[ "${cfg_libs}" == "-L${M}/lib -lpcap" ]] \
        || fail "pcap-config --libs is '${cfg_libs}', not -L${M}/lib -lpcap"
fi
ok "pcap-config ${v}: ${c} ${cfg_libs}"

# pkg-config, with only the moved copy's module directory.
command -v pkg-config >/dev/null 2>&1 || fail "no pkg-config on PATH (a depends.build of this recipe)"
pc() { env -u PKG_CONFIG_PATH PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" pkg-config "$@"; }
v="$(pc --modversion libpcap)" || fail "pkg-config --modversion libpcap"
[[ "${v}" == "${VERSION}" ]] || fail "pkg-config --modversion libpcap is '${v}', not ${VERSION}"
pc_cflags="$(squeeze "$(pc --cflags libpcap)")"
if (( static )); then
    pc_libs="$(squeeze "$(pc --static --libs libpcap)")"
else
    pc_libs="$(squeeze "$(pc --libs libpcap)")"
fi
case " ${pc_cflags} ${pc_libs} " in
    *rpath*) fail "libpcap.pc hands consumers an rpath: ${pc_libs}" ;;
esac
# pkg-config prints ${pcfiledir}-relative paths (<M>/lib/pkgconfig/../../include):
# each must resolve to the moved copy.
inc=""; libdir=""
for w in ${pc_cflags} ${pc_libs}; do
    case "${w}" in
        -I*) inc="$(cd "${w#-I}" && pwd -P)" ;;
        -L*) libdir="$(cd "${w#-L}" && pwd -P)" ;;
    esac
done
[[ "${inc}" == "${M}/include" ]] || fail "pkg-config --cflags libpcap ('${pc_cflags}') is not the moved include/"
[[ "${libdir}" == "${M}/lib" ]] || fail "pkg-config --libs libpcap ('${pc_libs}') is not the moved lib/"
case " ${pc_libs} " in *" -lpcap "*) ;; *) fail "pkg-config --libs libpcap has no -lpcap: ${pc_libs}" ;; esac
ok "pkg-config libpcap ${v}: ${pc_cflags} ${pc_libs}"

# Build the consumer both ways.  The -rpath is the test binary's own, naming the moved
# copy, so that is the libpcap it must load with LD_LIBRARY_PATH cleared.
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"
cflags_common=(-std=gnu11 -O1 -Wall -Wextra -Werror=implicit-function-declaration
               -Werror=deprecated-declarations)
# shellcheck disable=SC2086  # word splitting of the flag strings is intended
"${CC_BIN}" "${cflags_common[@]}" ${pc_cflags} "${CHECK_C}" -o "${T}/check-pc" \
    ${pc_libs} "-Wl,-rpath,${M}/lib" || fail "building check.c with pkg-config libpcap"
# shellcheck disable=SC2086
"${CC_BIN}" "${cflags_common[@]}" ${c} "${CHECK_C}" -o "${T}/check-config" \
    ${cfg_libs} "-Wl,-rpath,${M}/lib" || fail "building check.c with pcap-config"

for b in check-pc check-config; do
    needed="$(readelf -d "${T}/${b}" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p')"
    if (( static )); then
        if grep -q '^libpcap\.' <<<"${needed}"; then
            fail "${b} (static bundle) needs a shared libpcap"
        fi
    else
        grep -qx 'libpcap\.so\.1' <<<"${needed}" || fail "${b} does not need libpcap.so.1 (${needed//$'\n'/ })"
        loaded="$(env -u LD_LIBRARY_PATH ldd "${T}/${b}")"
        resolved="$(sed -n 's/^[[:space:]]*libpcap\.so\.1 => \([^ ]*\).*/\1/p' <<<"${loaded}")"
        [[ "${resolved}" == "${M}/lib/libpcap.so.1" ]] \
            || fail "${b} loads libpcap.so.1 from '${resolved}', not the moved copy"
    fi
done
if (( static )); then
    ok "check.c links libpcap.a, built with pkg-config and with pcap-config"
else
    ok "check.c, built with pkg-config and with pcap-config, loads the moved copy's lib/libpcap.so.1"
fi

echo "  check.c (pkg-config build):"
env -u LD_LIBRARY_PATH "${T}/check-pc" "${T}/w-pc" "${VERSION}" || fail "check.c (pkg-config build)"
echo "  check.c (pcap-config build):"
env -u LD_LIBRARY_PATH "${T}/check-config" "${T}/w-config" "${VERSION}" >/dev/null \
    || fail "check.c (pcap-config build)"
ok "the pcap-config build passes the same checks"

# The savefile check.c wrote is a classic little- or big-endian pcap file (microsecond
# magic a1b2c3d4), version 2.4, link type 1 (Ethernet).
hdr="$(od -An -tx1 -N24 "${T}/w-pc/frames.pcap" | tr -d ' \n')"
case "${hdr}" in
    d4c3b2a1020004000000000000000000ffff000001000000) ;;
    a1b2c3d40002000400000000000000000000ffff00000001) ;;
    *) fail "frames.pcap has an unexpected file header: ${hdr}" ;;
esac
ok "frames.pcap has a pcap 2.4 file header, snaplen 65535, LINKTYPE_ETHERNET"

# The capture modules compiled in, by a message each module's source has: Linux
# PF_PACKET with TPACKET_V3, usbmon and netfilter in; D-Bus, Bluetooth (both
# modules), RDMA and netmap out.  (The Bluetooth and D-Bus link-type names are in
# every build, so those are not what is looked for.)
if (( static )); then LIB="${M}/lib/libpcap.a"; else LIB="${M}/lib/libpcap.so.${VERSION}"; fi
for s in 'with TPACKET_V3' '/dev/usbmon%d' 'Linux netfilter log (NFLOG) interface' \
         'Linux netfilter queue (NFQUEUE) interface'; do
    grep -q -a -F -- "${s}" "${LIB}" || fail "${LIB##*/} lacks its capture module for '${s}'"
done
for s in 'D-Bus system bus' 'Bluetooth adapter number' 'bluetooth-monitor' \
         'not a known RDMA device' 'netmap open:'; do
    if grep -q -a -F -- "${s}" "${LIB}"; then
        fail "${LIB##*/} has a capture module that should be built out ('${s}')"
    fi
done
ok "capture modules: Linux (TPACKET_V3), usbmon, netfilter; no D-Bus, Bluetooth, RDMA or netmap"

if (( static )); then
    echo "-- libpcap test passed (static) --"
    exit 0
fi

# The shared library itself.
dyn="$(readelf -d "${LIB}")"
soname="$(sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
[[ "${soname}" == "libpcap.so.1" ]] || fail "libpcap.so.${VERSION} has SONAME '${soname}', not libpcap.so.1"
needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}" | sort)"
for n in ${needed}; do
    case "${n}" in
        libc.so.6|ld-linux*.so.*) ;;
        *) fail "libpcap.so.1 needs ${n} (only libc is expected)" ;;
    esac
done
runpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
IFS=: read -r -a _rp <<<"${runpath}"
for e in ${_rp[@]+"${_rp[@]}"}; do
    case "${e}" in
        '$ORIGIN'|'$ORIGIN/'*) ;;
        *) fail "libpcap.so.1 has the RUNPATH entry '${e}'" ;;
    esac
done
ok "libpcap.so.1 needs only ${needed//$'\n'/ }; RUNPATH '${runpath}'"

syms="$(nm -D --defined-only "${LIB}" | awk '{print $NF}')"
for s in pcap_create pcap_activate pcap_open_live pcap_open_offline pcap_findalldevs \
         pcap_compile pcap_setfilter pcap_offline_filter pcap_dump_open pcap_init \
         pcap_lib_version pcap_set_immediate_mode pcap_set_tstamp_precision; do
    grep -qx -- "${s}" <<<"${syms}" || fail "libpcap.so.1 does not export ${s}"
done
ok "libpcap.so.1 exports the capture, savefile and filter API"

echo "-- libpcap test passed --"
