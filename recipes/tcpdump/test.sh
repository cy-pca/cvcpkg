#!/usr/bin/env bash
# recipes/tcpdump/test.sh — run the installed tcpdump from a copy of the prefix moved
# somewhere else, with LD_LIBRARY_PATH cleared:
#   - it is 4.99.7 on libpcap 1.11 or a later 1.x, without libcrypto, libsmi or
#     libcap-ng, and loads libpcap.so.1 from the moved copy through its $ORIGIN/../lib
#     run path (or, in a static build, links none);
#   - it reads a pcap savefile this script writes (Ethernet frames: a DNS query, a TCP
#     SYN, an ICMP echo request, IPv6 NTP, an ARP request, a VLAN-tagged DNS query, a
#     VRRPv2 and a CARP advertisement) and prints what each one is; with -vv it finds
#     every checksum correct, and reports each one as bad in a second savefile where
#     one checksum per frame is broken; -e prints the link-layer headers, and -X the
#     exact hex and ASCII dump of the DNS query;
#   - BPF filters select exactly the expected frames; -d prints the compiled program;
#     a malformed filter is refused;
#   - tcpdump -w writes a filtered savefile, byte for byte the records it selected,
#     and passes one through a pipe to tcpdump -r;
#   - -D lists the "any" device; where this user may capture (root or CAP_NET_RAW) and
#     lo is up, it captures a UDP datagram sent to 127.0.0.1, otherwise says why not.
# Each check compares against what only a working feature prints, so it fails when
# that feature is broken.  Only files under one temporary directory and, for the
# live step, the loopback interface are used.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=4.99.7
echo "-- tcpdump test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) fail "this recipe builds for linux only, not ${CVC_PLATFORM}" ;;
esac

test -x "${P}/bin/tcpdump" || fail "bin/tcpdump missing or not executable"
test -s "${P}/share/man/man1/tcpdump.1" || fail "share/man/man1/tcpdump.1 missing"
if compgen -G "${P}/bin/tcpdump.*" >/dev/null; then
    fail "the second copy make install leaves (bin/tcpdump.${VERSION}) is still there"
fi
ok "bin/tcpdump and share/man/man1/tcpdump.1 present"

# A copy of the prefix at another path, with the prefix's libpcap, as a consumer's
# prefix would hold it, so nothing can come from the directory the package was built
# or installed in.  Every check reads its text from a variable or a here-string: with
# pipefail, `cmd | grep -q` fails when grep stops reading early.
T="$(mktemp -d)"
PIDS=()
cleanup() {
    local pid
    for pid in ${PIDS[@]+"${PIDS[@]}"}; do kill "${pid}" 2>/dev/null || true; done
    for pid in ${PIDS[@]+"${PIDS[@]}"}; do wait "${pid}" 2>/dev/null || true; done
    rm -rf "${T}"
}
trap cleanup EXIT
mkdir -p "${T}/moved/lib" "${T}/w"
cp -Rp "${P}/." "${T}/moved/"
if compgen -G "${CVC_DEPS_PREFIX:-/nonexistent}/lib/libpcap.so*" >/dev/null; then
    cp -Pp "${CVC_DEPS_PREFIX}"/lib/libpcap.so* "${T}/moved/lib/"
fi
M="$(cd "${T}/moved" && pwd -P)"
W="${T}/w"
TD="${M}/bin/tcpdump"
td() { env -u LD_LIBRARY_PATH "${TD}" "$@"; }

# --------------------------------------------------------------------- linkage
dyn="$(readelf -d "${TD}")"
needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}" | sort)"
runpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
for n in ${needed}; do
    case "${n}" in
        libpcap.so.1|libc.so.6|libm.so.6|libresolv.so.2|librt.so.1|libdl.so.2|libpthread.so.0|ld-linux*.so.*) ;;
        *) fail "bin/tcpdump needs ${n} (only libpcap.so.1 and glibc's libraries are expected)" ;;
    esac
done
IFS=: read -r -a _rp <<<"${runpath}"
for e in ${_rp[@]+"${_rp[@]}"}; do
    # shellcheck disable=SC2016  # the literal $ORIGIN
    case "${e}" in
        '$ORIGIN'|'$ORIGIN/'*) ;;
        *) fail "bin/tcpdump has the run path entry '${e}'" ;;
    esac
done
# The deps prefix says which build this is: a shared libpcap bundle ships
# lib/libpcap.so.1, a static one only lib/libpcap.a (the libpcap recipe's test
# checks both).  So a program that needs no libpcap.so.1 beside a shared libpcap,
# or one that needs it beside a static libpcap, is the wrong build.
pcap_so=""
if [[ -n "${CVC_DEPS_PREFIX:-}" ]]; then
    if [[ -e "${CVC_DEPS_PREFIX}/lib/libpcap.so.1" ]]; then pcap_so=1; else pcap_so=0; fi
fi
if grep -q -x 'libpcap\.so\.1' <<<"${needed}"; then
    static=0
    [[ "${pcap_so}" != 0 ]] || fail "bin/tcpdump needs libpcap.so.1, but ${CVC_DEPS_PREFIX} holds a static libpcap"
    loaded="$(env -u LD_LIBRARY_PATH ldd "${TD}")"
    resolved="$(sed -n 's/^[[:space:]]*libpcap\.so\.1 => \([^ ]*\).*/\1/p' <<<"${loaded}")"
    [[ -n "${resolved}" && "$(cd "$(dirname "${resolved}")" && pwd -P)/libpcap.so.1" == "${M}/lib/libpcap.so.1" ]] \
        || fail "bin/tcpdump loads libpcap.so.1 from '${resolved:-nowhere}', not the moved copy (run path '${runpath}')"
    ok "bin/tcpdump needs ${needed//$'\n'/ }; run path '${runpath}' loads the moved copy's lib/libpcap.so.1"
else
    static=1
    if grep -q '^libpcap\.' <<<"${needed}"; then
        fail "bin/tcpdump needs ${needed//$'\n'/ }"
    fi
    [[ "${pcap_so}" != 1 ]] \
        || fail "bin/tcpdump needs no libpcap.so.1, but ${CVC_DEPS_PREFIX} holds a shared libpcap: ${needed//$'\n'/ }"
    # A static libpcap is inside the program: its version string is.
    grep -q -a -F 'libpcap version 1.' "${TD}" || fail "bin/tcpdump links no libpcap at all"
    ok "bin/tcpdump links libpcap statically; needs ${needed//$'\n'/ }"
fi

# --------------------------------------------------------------------- version
v="$(td --version 2>&1)" || fail "tcpdump --version: ${v}"
grep -q -x -F "tcpdump version ${VERSION}" <<<"${v}" || fail "tcpdump --version does not report ${VERSION}: ${v}"
pcapv="$(sed -n 's/^libpcap version \([0-9][0-9.]*\).*/\1/p' <<<"${v}")"
# The runtime dependency is libpcap ^1.11: 1.11.0 or any later 1.x.
if ! [[ "${pcapv}" =~ ^1\.([0-9]+)\.[0-9] ]] || (( BASH_REMATCH[1] < 11 )); then
    fail "tcpdump runs on libpcap '${pcapv}', not 1.11 or a later 1.x: ${v}"
fi
if grep -q -i -E 'openssl|libressl|smi-library' <<<"${v}"; then
    fail "tcpdump --version names a library it should be built without: ${v}"
fi
echo "    ${v//$'\n'/ | }"
ok "tcpdump ${VERSION} on libpcap ${pcapv}, without libcrypto or libsmi"
# The options configure enables by what libpcap has (-j, -Q, --immediate-mode,
# --time-stamp-precision) are there; the libcrypto and libsmi ones (-E, -M, -m) not.
usage="$(td --help 2>&1)" || fail "tcpdump --help: ${usage}"
for o in '-j tstamptype' '-Q in|out|inout' '--immediate-mode' '--time-stamp-precision precision'; do
    grep -q -F -- "[ ${o} ]" <<<"${usage}" || fail "tcpdump --help does not list ${o}: ${usage}"
done
for o in '-E' '-M' '-m'; do
    if grep -q -F -- "[ ${o} " <<<"${usage}"; then
        fail "tcpdump --help lists ${o}, an option of a library it is built without"
    fi
done
ok "tcpdump --help lists -j, -Q, --immediate-mode and --time-stamp-precision, and no -E, -M or -m"

# ------------------------------------------------------------------- savefile
# Ethernet frames, built here with correct IPv4 header, ICMP, TCP, UDP, VRRP and
# CARP checksums, addressed in the documentation ranges (RFC 5737, RFC 3849).
ip4hex() { local IFS=.; read -r -a o <<<"$1"; printf '%02x%02x%02x%02x' "${o[@]}"; }
h16() { printf '%04x' "$1"; }
# The Internet checksum (RFC 1071) of a hex string.
csum() {
    local h="$1" s=0 i
    (( ${#h} % 4 )) && h="${h}00"
    for (( i = 0; i < ${#h}; i += 4 )); do s=$(( s + 16#${h:i:4} )); done
    while (( s >> 16 )); do s=$(( (s & 0xffff) + (s >> 16) )); done
    printf '%04x' $(( ~s & 0xffff ))
}
hexlen() { echo $(( ${#1} / 2 )); }
# ip4 PROTO SRC DST TTL PAYLOAD: an IPv4 header (DF, id 0x1234) and the payload.
ip4() {
    local proto="$1" src dst ttl="$4" pl="$5" hdr
    src="$(ip4hex "$2")"; dst="$(ip4hex "$3")"
    hdr="4500$(h16 $(( 20 + $(hexlen "${pl}") )))12344000$(printf '%02x%02x' "${ttl}" "${proto}")0000${src}${dst}"
    printf '%s' "${hdr:0:20}$(csum "${hdr}")${hdr:24}${pl}"
}
# l4sum PROTO SRCHEX DSTHEX SEGMENT-WITH-ZERO-CKSUM: the TCP/UDP checksum over the
# IPv4 or IPv6 pseudo-header.
l4sum() {
    local proto="$1" src="$2" dst="$3" seg="$4" len
    len="$(hexlen "${seg}")"
    if (( ${#src} == 8 )); then
        csum "${src}${dst}00$(printf '%02x' "${proto}")$(h16 "${len}")${seg}"
    else
        csum "${src}${dst}$(printf '%08x' "${len}")000000$(printf '%02x' "${proto}")${seg}"
    fi
}
udp() {   # udp SRCHEX DSTHEX SPORT DPORT DATA
    local seg
    seg="$(h16 "$3")$(h16 "$4")$(h16 $(( 8 + $(hexlen "$5") )))0000$5"
    printf '%s' "${seg:0:12}$(l4sum 17 "$1" "$2" "${seg}")${seg:16}"
}
# A DNS query (id 0x1234, recursion desired) for an A record.
dnsq() {
    local name="$1" q="" label
    local IFS=.
    for label in ${name}; do q="${q}$(printf '%02x' "${#label}")$(printf '%s' "${label}" | od -An -tx1 | tr -d ' \n')"; done
    printf '%s' "123401000001000000000000${q}0000010001"
}
MAC_A=02005e000001 MAC_B=02005e000002
A=192.0.2.1 B=198.51.100.2
AH="$(ip4hex "${A}")" BH="$(ip4hex "${B}")"
V6A=20010db8000000000000000000000001 V6B=20010db8000000000000000000000002

F=()
# 0: IPv4 UDP 192.0.2.1.40001 > 198.51.100.2.53, DNS A? example.com.
F+=("${MAC_B}${MAC_A}0800$(ip4 17 "${A}" "${B}" 64 "$(udp "${AH}" "${BH}" 40001 53 "$(dnsq example.com)")")")
# 1: IPv4 TCP SYN 192.0.2.1.40000 > 198.51.100.2.80, seq 1000, win 65535: ports,
# seq, ack, data offset 5 + SYN, window, checksum, urgent pointer.
tcp="$(h16 40000)$(h16 80)$(printf '%08x' 1000)00000000""5002""$(h16 65535)""0000""0000"
tcp="${tcp:0:32}$(l4sum 6 "${AH}" "${BH}" "${tcp}")${tcp:36}"
F+=("${MAC_B}${MAC_A}0800$(ip4 6 "${A}" "${B}" 64 "${tcp}")")
# 2: ICMP echo request, id 1, seq 1, "ping".
icmp="0800000000010001$(printf ping | od -An -tx1 | tr -d ' \n')"
icmp="${icmp:0:4}$(csum "${icmp}")${icmp:8}"
F+=("${MAC_B}${MAC_A}0800$(ip4 1 "${A}" "${B}" 64 "${icmp}")")
# 3: IPv6 UDP [2001:db8::1].123 > [2001:db8::2].123, an NTPv4 client request.
ntp="23$(printf '%094d' 0)"
u6="$(udp "${V6A}" "${V6B}" 123 123 "${ntp}")"
F+=("${MAC_B}${MAC_A}86dd60000000$(h16 "$(hexlen "${u6}")")1140${V6A}${V6B}${u6}")
# 4: ARP request, broadcast: who has 198.51.100.2? tell 192.0.2.1 (padded to 60 bytes).
arp="ffffffffffff${MAC_A}08060001080006040001${MAC_A}${AH}000000000000${BH}"
F+=("${arp}$(printf '%036d' 0)")
# 5: 802.1Q VLAN 100, IPv4 UDP 192.0.2.1.40002 > 198.51.100.53.53, DNS A? lab.example.
C=198.51.100.53
F+=("${MAC_B}${MAC_A}810000640800$(ip4 17 "${A}" "${C}" 64 "$(udp "${AH}" "$(ip4hex "${C}")" 40002 53 "$(dnsq lab.example)")")")
# 6: VRRPv2 advertisement to 224.0.0.18 from the VRID 1 virtual MAC: version 2 type 1,
# vrid 1, prio 100, 1 address, auth none, interval 1 s, checksum, 192.0.2.254, and 8
# bytes of (unused) authentication data.
vrrp="21""01""64""01""00""01""0000""$(ip4hex 192.0.2.254)""0000000000000000"
vrrp="${vrrp:0:12}$(csum "${vrrp}")${vrrp:16}"
F+=("01005e000012""00005e000101""0800$(ip4 112 "${A}" 224.0.0.18 255 "${vrrp}")")
# 7: CARP advertisement (also IP protocol 112): version 2 type 1, vhid 2, advskew 0,
# authlen 7, demotion 0, advbase 1, checksum, counter 42, and a 20-byte HMAC.
carp="21""02""00""07""00""01""0000""$(printf '%016x' 42)""$(printf 'a5%.0s' {1..20})"
carp="${carp:0:12}$(csum "${carp}")${carp:16}"
F+=("01005e000012""00005e000102""0800$(ip4 112 "${A}" 224.0.0.18 255 "${carp}")")

le32() { printf '%02x%02x%02x%02x' $(( $1 & 255 )) $(( $1 >> 8 & 255 )) $(( $1 >> 16 & 255 )) $(( $1 >> 24 & 255 )); }
BASE=1767225600   # 2026-01-01T00:00:00Z
PCAP_HDR="d4c3b2a10200040000000000000000000000040001000000"   # 2.4, snaplen 262144, EN10MB
# record I FRAME: a pcap record header (time stamp BASE + I s + 1000 * (I + 1) us,
# captured and original length) and the frame.
record() {
    local n
    n="$(hexlen "$2")"
    printf '%s' "$(le32 $(( BASE + $1 )))$(le32 $(( 1000 * ($1 + 1) )))$(le32 "${n}")$(le32 "${n}")$2"
}
# writehex HEX FILE
# shellcheck disable=SC2001  # bash 5.1 (the fleet's) has no & in ${var//pat/rep}
writehex() { printf '%b' "$(sed 's/../\\x&/g' <<<"$1")" > "$2"; }
REC=()
for i in "${!F[@]}"; do REC+=("$(record "${i}" "${F[i]}")"); done
writehex "${PCAP_HDR}$(printf '%s' ${REC[@]+"${REC[@]}"})" "${W}/frames.pcap"
NF="${#F[@]}"

# ---------------------------------------------------------------- tcpdump -r
out="$(td -nn -tt -r "${W}/frames.pcap" 2>"${W}/r.err")" || fail "tcpdump -r frames.pcap: $(cat "${W}/r.err")"
grep -q "^reading from file ${W}/frames.pcap, link-type EN10MB (Ethernet), snapshot length 262144$" "${W}/r.err" \
    || fail "tcpdump -r does not report the file's link type and snapshot length: $(cat "${W}/r.err")"
want=(
    "1767225600.001000 IP ${A}.40001 > ${B}.53: 4660+ A? example.com. (29)"
    "1767225601.002000 IP ${A}.40000 > ${B}.80: Flags [S], seq 1000, win 65535, length 0"
    "1767225602.003000 IP ${A} > ${B}: ICMP echo request, id 1, seq 1, length 12"
    "1767225603.004000 IP6 2001:db8::1.123 > 2001:db8::2.123: NTPv4, Client, length 48"
    "1767225604.005000 ARP, Request who-has ${B} tell ${A}, length 46"
    "1767225605.006000 IP ${A}.40002 > ${C}.53: 4660+ A? lab.example. (29)"
    "1767225606.007000 IP ${A} > 224.0.0.18: VRRPv2, Advertisement, vrid 1, prio 100, authtype none, intvl 1s, length 20"
    # The CARP advertisement, read as VRRP (the default for protocol 112): vhid 2,
    # advskew 0 and demotion 0 stand where VRRP has vrid, priority and auth type.
    "1767225607.008000 IP ${A} > 224.0.0.18: VRRPv2, Advertisement, vrid 2, prio 0, authtype none, intvl 1s, length 36"
)
# One element per line (no mapfile: macOS's bash 3.2 has none).
got=()
while IFS= read -r l; do got+=("${l}"); done <<<"${out}"
(( ${#got[@]} == NF && ${#want[@]} == NF )) || fail "tcpdump -r printed ${#got[@]} lines for ${NF} frames: ${out}"
for i in "${!want[@]}"; do
    [[ "${got[i]}" == "${want[i]}" ]] || fail "frame ${i}: tcpdump printed '${got[i]}', expected '${want[i]}'"
done
ok "tcpdump -r decodes the ${NF} frames of a pcap savefile (DNS, TCP, ICMP, IPv6 NTP, ARP, VLAN, VRRP, CARP as VRRP)"

# CARP shares IP protocol 112 with VRRP; -T carp decodes it as CARP, and with -v
# verifies its checksum (a bad one is reported below).
carp_only='ip proto 112 and ether src 00:00:5e:00:01:02'
out="$(td -nn -t -T carp -r "${W}/frames.pcap" "${carp_only}" 2>/dev/null)" || fail "tcpdump -T carp"
[[ "${out}" == "IP ${A} > 224.0.0.18: CARPv2-advertise 36: vhid=2 advbase=1 advskew=0 authlen=7 counter=42" ]] \
    || fail "tcpdump -T carp printed '${out}'"
carp_v="$(td -nn -t -v -T carp -r "${W}/frames.pcap" "${carp_only}" 2>/dev/null)" || fail "tcpdump -v -T carp"
grep -q -F "CARPv2-advertise 36: vhid=2 advbase=1 advskew=0 authlen=7 counter=42" <<<"${carp_v}" \
    || fail "tcpdump -v -T carp printed '${carp_v}'"
ok "tcpdump -T carp decodes the CARP advertisement: ${out#*: }"

# -vv: every checksum above must verify, and the IP, VRRP and DNS details print.
# tcpdump prints "[udp sum ok]" and "cksum 0x.... (correct)" for UDP and TCP, and
# nothing for a good IPv4 header, ICMP, VRRP or CARP checksum; those it reports
# only when bad, which the next check shows it does.
out="$(td -nn -vv -r "${W}/frames.pcap" 2>/dev/null)" || fail "tcpdump -vv -r"
if grep -q -i -E 'bad|wrong|incorrect|invalid|\[\|' <<<"${out}${carp_v}"; then
    fail "tcpdump -vv finds a bad checksum or a truncated frame: ${out}${carp_v}"
fi
for s in "IP (tos 0x0, ttl 64, id 4660, offset 0, flags [DF], proto UDP (17), length 57)" \
         "${A}.40001 > ${B}.53: [udp sum ok] 4660+ A? example.com. (29)" \
         "2001:db8::1.123 > 2001:db8::2.123: [udp sum ok] NTPv4, Client, length 48" \
         "proto VRRP (112), length 40)" "vrid 1, prio 100, authtype none, intvl 1s, length 20, addrs: 192.0.2.254"; do
    grep -q -F -- "${s}" <<<"${out}" || fail "tcpdump -vv output lacks '${s}': ${out}"
done
grep -q -E "^    ${A//./\\.}\.40000 > ${B//./\\.}\.80: Flags \[S\], cksum 0x[0-9a-f]{4} \(correct\), seq 1000, win 65535, length 0$" <<<"${out}" \
    || fail "tcpdump -vv does not find the TCP checksum correct: ${out}"
ok "tcpdump -vv finds the IPv4, TCP, UDP, ICMP, VRRP and CARP checksums correct and prints the details"

# The same frames, each with one checksum broken (one byte inverted): -vv must say
# so for each.  Byte offsets are into the Ethernet frame (14-byte header; 20-byte
# IPv4 or 40-byte IPv6 header).
corrupt() { local h="$1" at=$(( $2 * 2 )); printf '%s%02x%s' "${h:0:at}" $(( 16#${h:at:2} ^ 0xff )) "${h:at+2}"; }
BAD=("$(corrupt "${F[2]}" 24)" "$(corrupt "${F[2]}" 36)" "$(corrupt "${F[0]}" 40)" "$(corrupt "${F[3]}" 60)"
     "$(corrupt "${F[1]}" 50)" "$(corrupt "${F[6]}" 40)" "$(corrupt "${F[7]}" 40)")
bad_want=("IPv4 header:, bad cksum " "ICMP: (wrong icmp cksum " "UDP:[bad udp cksum 0x" "UDP over IPv6:[bad udp cksum 0x"
          "TCP: (incorrect -> 0x" "VRRP:, (bad vrrp cksum " "CARP: (bad carp cksum ")
REC_BAD=()
for i in "${!BAD[@]}"; do REC_BAD+=("$(record "${i}" "${BAD[i]}")"); done
writehex "${PCAP_HDR}$(printf '%s' ${REC_BAD[@]+"${REC_BAD[@]}"})" "${W}/bad.pcap"
# One line per frame: -vv continues a frame's decode on indented lines.
out="$(td -nn -vv -r "${W}/bad.pcap" 'not ether src 00:00:5e:00:01:02' 2>/dev/null)" || fail "tcpdump -vv -r bad.pcap"
out="${out}"$'\n'"$(td -nn -vv -T carp -r "${W}/bad.pcap" "${carp_only}" 2>/dev/null)" || fail "tcpdump -vv -T carp -r bad.pcap"
got=()
while IFS= read -r l; do got+=("${l}"); done \
    < <(awk '/^[^ \t]/ { if (l != "") print l; l = $0; next } { l = l " " $0 } END { if (l != "") print l }' <<<"${out}")
(( ${#got[@]} == ${#BAD[@]} )) || fail "tcpdump -vv printed ${#got[@]} frames of bad.pcap's ${#BAD[@]}: ${out}"
for i in "${!bad_want[@]}"; do
    [[ "${got[i]}" == *"${bad_want[i]#*:}"* ]] \
        || fail "tcpdump -vv does not report the broken ${bad_want[i]%%:*} checksum ('${bad_want[i]#*:}'): ${got[i]}"
    if [[ "$(grep -o -i -E 'bad|wrong|incorrect' <<<"${got[i]}" | wc -l)" != 1 ]]; then
        fail "tcpdump -vv reports more than the broken ${bad_want[i]%%:*} checksum: ${got[i]}"
    fi
done
ok "tcpdump -vv reports each broken checksum (${#BAD[@]}: IPv4 header, ICMP, UDP, UDP over IPv6, TCP, VRRP, CARP)"

# -e: link-layer headers, with the 802.1Q tag.
out="$(td -nn -e -r "${W}/frames.pcap" 'vlan 100 and udp port 53' 2>/dev/null)" || fail "tcpdump -e -r"
grep -q -F "02:00:5e:00:00:01 > 02:00:5e:00:00:02, ethertype 802.1Q (0x8100), length 75: vlan 100, p 0, ethertype IPv4 (0x0800), ${A}.40002 > ${C}.53:" <<<"${out}" \
    || fail "tcpdump -e does not show the VLAN tag: ${out}"
ok "tcpdump -e shows the 802.1Q tag (vlan 100) and MAC addresses"

# -X: the DNS query's IPv4 packet in hex and ASCII, exactly as tcpdump lays it out
# (print-ascii.c): per 16 bytes, a tab, the offset, the bytes as 4-digit groups
# padded to 40 columns, two spaces, then each byte as itself if it is printable and
# not a space, else a dot.  So -x (no ASCII column), -XX (the Ethernet header too)
# or a wrong byte in either column all fail.
xdump() {
    local h="$1" off=0 row hx asc i b
    while [[ -n "${h}" ]]; do
        row="${h:0:32}" h="${h:32}" hx="" asc=""
        for (( i = 0; i < ${#row}; i += 2 )); do
            (( i % 4 )) || hx+=" "
            hx+="${row:i:2}"
            b=$(( 16#${row:i:2} ))
            if (( b > 0x20 && b < 0x7f )); then asc+="$(printf '%b' "\\x${row:i:2}")"; else asc+="."; fi
        done
        printf '\t0x%04x: %-40s  %s\n' "${off}" "${hx}" "${asc}"
        off=$(( off + 16 ))
    done
}
out="$(td -nn -tt -X -r "${W}/frames.pcap" 'udp port 53' 2>/dev/null)" || fail "tcpdump -X -r"
xwant="${want[0]}"$'\n'"$(xdump "${F[0]:28}")"
[[ "${out}" == "${xwant}" ]] || fail "tcpdump -X printed"$'\n'"${out}"$'\n'"expected"$'\n'"${xwant}"
ok "tcpdump -X prints the DNS query's $(( $(hexlen "${F[0]}") - 14 )) bytes in hex and ASCII, row for row ($(( $(wc -l <<<"${out}") - 1 )) rows)"

# ------------------------------------------------------------------- filters
# selected FILTER: the numbers of the frames FILTER selects, read off their time
# stamps (frame I is at BASE + I s), so a filter that selects other frames of the
# same count fails too.
selected() {
    local o s sel=()
    o="$(td -nn -tt -r "${W}/frames.pcap" "$@" 2>/dev/null)" || return 1
    if [[ -n "${o}" ]]; then
        while read -r s _; do sel+=("$(( ${s%%.*} - BASE ))"); done <<<"${o}"
    fi
    echo "${sel[*]-}"
}
# Each entry is FRAMES:FILTER, the frames FILTER must select (digits and spaces,
# so the first colon ends them) and the filter.  (Not an associative array:
# macOS's bash 3.2 has none.)
want_sel=(
    '0:udp port 53'
    '5:vlan 100 and udp port 53'
    '1:tcp dst port 80 and tcp[tcpflags] & tcp-syn != 0'
    '2:icmp[icmptype] == icmp-echo'
    '3:ip6 and udp port 123'
    '4:arp and ether broadcast'
    '6 7:ip proto 112 and dst host 224.0.0.18'
    '0 1 2 6 7:ip'
    '0 1 2 4:host 198.51.100.2'
    '4 5:not ip and not ip6'
    '0 1 2 3 4 5:ether src 02:00:5e:00:00:01'
    '4 6 7:ether multicast'
    ':tcp port 443'
)
for entry in "${want_sel[@]}"; do
    frames="${entry%%:*}" expr="${entry#*:}"
    s="$(selected "${expr}")" || fail "tcpdump -r with the filter '${expr}' failed"
    [[ "${s}" == "${frames}" ]] \
        || fail "filter '${expr}' selected frames '${s}', expected '${frames}'"
done
ok "${#want_sel[@]} BPF filter expressions select exactly the expected frames"

# -d: the program for this filter, not just any: it tests the IPv4 and IPv6
# ethertypes, protocol 6 and port 80, and returns the snapshot length or 0.
out="$(td -d -r "${W}/frames.pcap" 'tcp dst port 80' 2>/dev/null)" || fail "tcpdump -d"
for re in '^\(000\) ldh +\[12\]$' 'jeq +#0x800 ' 'jeq +#0x86dd ' 'jeq +#0x6 ' 'jeq +#0x50 ' \
          '^\([0-9]+\) ret +#262144$' '^\([0-9]+\) ret +#0$'; do
    grep -q -E -- "${re}" <<<"${out}" || fail "tcpdump -d 'tcp dst port 80' has no line matching '${re}': ${out}"
done
if grep -q -v -E '^\([0-9]{3}\) [a-z]+( |$)' <<<"${out}"; then
    fail "tcpdump -d prints something other than instructions: ${out}"
fi
ok "tcpdump -d prints the compiled BPF program ($(wc -l <<<"${out}") instructions)"

if err="$(td -r "${W}/frames.pcap" 'tcp port 80 and and' 2>&1)"; then
    fail "tcpdump accepted the filter 'tcp port 80 and and'"
fi
grep -q 'syntax error' <<<"${err}" || fail "tcpdump refused 'tcp port 80 and and' without a syntax error: ${err}"
ok "tcpdump refuses a malformed filter: ${err##*$'\n'}"

# ---------------------------------------------------------------- tcpdump -w
td -r "${W}/frames.pcap" -w "${W}/dns.pcap" 'udp port 53 or arp' 2>/dev/null || fail "tcpdump -r ... -w dns.pcap"
# The same header frames.pcap has (little-endian microsecond magic, version 2.4,
# snapshot length 262144, LINKTYPE_ETHERNET), then frames 0 and 4's records as they
# are in frames.pcap: time stamps, lengths and bytes.
hdr="$(od -An -tx1 -N24 "${W}/dns.pcap" | tr -d ' \n')"
[[ "${hdr}" == "${PCAP_HDR}" ]] || fail "tcpdump -w wrote the pcap file header ${hdr}, not ${PCAP_HDR}"
got_hex="$(od -An -v -tx1 "${W}/dns.pcap" | tr -d ' \n')"
[[ "${got_hex}" == "${PCAP_HDR}${REC[0]}${REC[4]}" ]] \
    || fail "tcpdump -w wrote ${got_hex}, not the header and records 0 and 4: ${PCAP_HDR}${REC[0]}${REC[4]}"
out="$(td -nn -tt -r "${W}/dns.pcap" 2>/dev/null)" || fail "tcpdump -r dns.pcap"
[[ "${out}" == "${want[0]}"$'\n'"${want[4]}" ]] || fail "dns.pcap read back as: ${out}"
ok "tcpdump -w wrote a filtered pcap savefile (2 of ${NF} frames, byte for byte) that tcpdump -r reads back"

out="$(td -r "${W}/frames.pcap" -w - icmp 2>/dev/null | td -nn -tt -r - 2>/dev/null)" || fail "tcpdump -w - | tcpdump -r -"
[[ "${out}" == "${want[2]}" ]] || fail "tcpdump -w - | tcpdump -r - printed: ${out}"
ok "tcpdump -w - | tcpdump -r - passes a savefile through a pipe"

# ------------------------------------------------------------------- devices
devs="$(td -D 2>&1)" || fail "tcpdump -D: ${devs}"
grep -q -E '^[0-9]+\.any ' <<<"${devs}" || fail "tcpdump -D lists no 'any' device: ${devs}"
if grep -q -E '^[0-9]+\.(dbus-|bluetooth)' <<<"${devs}"; then
    fail "tcpdump -D lists a D-Bus or Bluetooth device: ${devs}"
fi
ok "tcpdump -D lists $(wc -l <<<"${devs}") devices, among them any"

# ----------------------------------------------------------- live capture (lo)
live() {
    if ! grep -q -E '^[0-9]+\.lo \[.*Up' <<<"${devs}"; then
        echo "  SKIP: live capture: tcpdump -D does not list lo as up"
        return 0
    fi
    local port=$(( 40000 + RANDOM % 20000 )) payload="cvcpkg-tcpdump-test-$$" i pid
    env -u LD_LIBRARY_PATH "${TD}" -i lo -nn -U -c 1 -w "${W}/live.pcap" \
        "udp and dst host 127.0.0.1 and dst port ${port}" 2>"${W}/live.err" &
    pid=$!
    PIDS+=("${pid}")
    for (( i = 0; i < 100; i++ )); do
        grep -q '^tcpdump: listening on lo' "${W}/live.err" 2>/dev/null && break
        if ! kill -0 "${pid}" 2>/dev/null; then
            wait "${pid}" 2>/dev/null || true
            if grep -q -i -E "permission|not permitted" "${W}/live.err"; then
                echo "  SKIP: live capture on lo: $(head -n 1 "${W}/live.err")"
                return 0
            fi
            fail "tcpdump -i lo exited: $(cat "${W}/live.err")"
        fi
        sleep 0.1
    done
    grep -q '^tcpdump: listening on lo' "${W}/live.err" || fail "tcpdump -i lo is not listening after 10 s: $(cat "${W}/live.err")"
    for (( i = 0; i < 50; i++ )); do
        printf '%s' "${payload}" > "/dev/udp/127.0.0.1/${port}" 2>/dev/null || true
        kill -0 "${pid}" 2>/dev/null || break
        sleep 0.1
    done
    if kill -0 "${pid}" 2>/dev/null; then
        fail "tcpdump -i lo -c 1 captured nothing in 5 s: $(cat "${W}/live.err")"
    fi
    wait "${pid}" || fail "tcpdump -i lo failed: $(cat "${W}/live.err")"
    local o
    o="$(td -nn -A -r "${W}/live.pcap" 2>/dev/null)" || fail "tcpdump -r live.pcap"
    grep -q -F "127.0.0.1.${port}: UDP, length ${#payload}" <<<"${o}" || fail "live.pcap holds: ${o}"
    grep -q -F "${payload}" <<<"${o}" || fail "live.pcap lacks the datagram's payload: ${o}"
    ok "captured a UDP datagram to 127.0.0.1:${port} on lo and read it back"
}
live

if (( static )); then
    echo "-- tcpdump test passed (static) --"
else
    echo "-- tcpdump test passed --"
fi
