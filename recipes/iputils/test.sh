#!/usr/bin/env bash
# recipes/iputils/test.sh -- test ping, tracepath and arping: the installed
# files carry no setuid bit or capabilities, and from a copy of the prefix moved
# somewhere else they are iputils 20250605 and load only the C library.  Then,
# in a user and network namespace of the test's own (unshare -rn, which sees
# none of the host's interfaces), ping 127.0.0.1 and ::1 with the lab's options
# over a raw socket (as root) and over an ICMP datagram socket (ping_group_range
# set, with and without CAP_NET_RAW, and as a user other than root, in a nested
# user namespace, where ping's interval limits for users must hold), check that
# ping4 and ping6 keep to their address family and that -O reports unanswered
# requests, trace to 127.0.0.1 with tracepath, and arping an address on a TAP
# interface whose other end answers ARP.  Without unshare -rn, ping runs on the
# host's loopback when this user may ping there, and is skipped otherwise.
set -euo pipefail

RUN=()    # what ping runs under: empty, setpriv dropping CAP_NET_RAW, or unshare
PING=ping # the name ping_lab runs it as: ping, ping4 or ping6
fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }
skip() { echo "  SKIP: $*"; }

# ping's -D timestamp, then the reply line (-v adds the ICMP identifier).
_reply_re() { printf '^\\[[0-9]+\\.[0-9]{6}\\] 64 bytes from %s: icmp_seq=%s( ident=[0-9]+)? ttl=64 time=[0-9.]+ ms$' "$1" "$2"; }

# ping_lab NAME DST [ARGS...]: ping DST three times with the lab's options and
# check every reply came back, timestamped.  Prints ping's output (stdout and
# stderr) in ${out}.
ping_lab() {
    local name="$1" dst="$2"; shift 2
    local rc=0
    out="$(${RUN[@]+"${RUN[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/${PING}" -D -O -i 0.2 -W 1 -c 3 "$@" "${dst}" 2>&1)" || rc=$?
    (( rc == 0 )) || fail "${name}: ping exited ${rc}:"$'\n'"${out}"
    local seq
    for seq in 1 2 3; do
        grep -Eq -- "$(_reply_re "${dst//./\\.}" "${seq}")" <<<"${out}" \
            || fail "${name}: no timestamped reply for icmp_seq=${seq}:"$'\n'"${out}"
    done
    grep -q '^3 packets transmitted, 3 received, 0% packet loss' <<<"${out}" \
        || fail "${name}: not 3 of 3 received:"$'\n'"${out}"
    if grep -q 'no answer yet' <<<"${out}"; then
        fail "${name}: -O reported a missing reply:"$'\n'"${out}"
    fi
}

# socktype_of FAMILY: the socket type ping -v reported for sock4 or sock6.
socktype_of() {
    sed -n "s/.*${1}\.fd: [0-9]* (socktype: \(SOCK_[A-Z]*\)).*/\1/p" <<<"${out}"
}

# refused NAME MESSAGE CMD...: CMD must exit 2 and print MESSAGE (a fixed string).
refused() {
    local name="$1" msg="$2"; shift 2
    local rc=0
    out="$("$@" 2>&1)" || rc=$?
    if (( rc != 2 )) || ! grep -q -F -e "${msg}" <<<"${out}"; then
        fail "${name}: exit ${rc}, not 2 with '${msg}':"$'\n'"${out}"
    fi
}

# --- inside the namespace: unshare -rn bash test.sh __netns <moved prefix> <tmp> ---
in_netns() {
    M="$1" T="$2"
    local py=(python3 -I)
    # The ARP responder below must not outlive a failed check: it would keep the
    # namespace (and itself) alive, blocked reading its TAP device.
    RPID=""
    trap '[[ -z "${RPID}" ]] || kill "${RPID}" 2>/dev/null || true' EXIT

    # The namespace's loopback starts down.
    "${py[@]}" "${T}/ifup.py" lo || fail "could not bring up lo in the namespace"
    local v6=0
    grep -q '^0\{31\}1 .* lo$' /proc/net/if_inet6 2>/dev/null && v6=1
    (( v6 )) || skip "no ::1 on the namespace's loopback (IPv6 disabled): IPv6 not pinged"

    local grp=/proc/sys/net/ipv4/ping_group_range
    local nr=()
    command -v setpriv >/dev/null 2>&1 && nr=(setpriv --inh-caps=-net_raw --bounding-set=-net_raw --)

    # A new network namespace starts with an empty ping_group_range ("1 0"): no
    # group may open an ICMP datagram socket, so root gets EACCES and falls back
    # to a raw socket.
    RUN=()
    ping_lab "root, raw socket" 127.0.0.1 -v
    [[ "$(socktype_of sock4)" == SOCK_RAW ]] || fail "root without ping_group_range did not use a raw socket:"$'\n'"${out}"
    ping_lab "root, raw socket, -I 127.0.0.1" 127.0.0.1 -I 127.0.0.1
    ping_lab "root, raw socket, -I lo" 127.0.0.1 -I lo
    if (( v6 )); then
        ping_lab "root, raw socket, IPv6" ::1 -v
        [[ "$(socktype_of sock6)" == SOCK_RAW ]] || fail "root IPv6 did not use a raw socket:"$'\n'"${out}"
        ping_lab "root, raw socket, IPv6, -I ::1" ::1 -I ::1
    fi
    ok "ping -D -O -i 0.2 -W 1 over a raw socket as root: 127.0.0.1$( (( v6 )) && echo ' and ::1'), -I address and -I lo"

    # Without CAP_NET_RAW, as an unprivileged user runs ping, and without
    # ping_group_range, ping is refused, so what makes it work below is the sysctl.
    local rc
    if (( ${#nr[@]} )); then
        rc=0
        out="$(${nr[@]+"${nr[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/ping" -c 1 -W 1 127.0.0.1 2>&1)" || rc=$?
        (( rc == 2 )) || fail "ping without CAP_NET_RAW or ping_group_range exited ${rc}, not 2:"$'\n'"${out}"
        grep -q 'socket: Operation not permitted' <<<"${out}" \
            || fail "ping without CAP_NET_RAW or ping_group_range: unexpected error:"$'\n'"${out}"
        ok "without CAP_NET_RAW or ping_group_range, ping is refused"
    fi

    # ping_group_range covering the namespace root's group (the only one mapped):
    # an ICMP datagram socket, with or without CAP_NET_RAW.
    echo "0 0" > "${grp}"
    ping_lab "datagram socket" 127.0.0.1 -v
    [[ "$(socktype_of sock4)" == SOCK_DGRAM ]] || fail "ping_group_range set, but ping did not use an ICMP datagram socket:"$'\n'"${out}"
    if (( v6 )); then
        ping_lab "datagram socket, IPv6" ::1 -v
        [[ "$(socktype_of sock6)" == SOCK_DGRAM ]] || fail "IPv6 did not use an ICMP datagram socket:"$'\n'"${out}"
    fi
    if (( ${#nr[@]} )); then
        RUN=(${nr[@]+"${nr[@]}"})
        ping_lab "datagram socket without CAP_NET_RAW" 127.0.0.1 -v
        [[ "$(socktype_of sock4)" == SOCK_DGRAM ]] || fail "ping without CAP_NET_RAW did not use a datagram socket:"$'\n'"${out}"
        ping_lab "datagram socket without CAP_NET_RAW, -I 127.0.0.1" 127.0.0.1 -I 127.0.0.1
        ping_lab "datagram socket without CAP_NET_RAW, -I lo" 127.0.0.1 -I lo
        if (( v6 )); then
            ping_lab "datagram socket without CAP_NET_RAW, IPv6" ::1 -v
            [[ "$(socktype_of sock6)" == SOCK_DGRAM ]] || fail "IPv6 ping without CAP_NET_RAW did not use a datagram socket:"$'\n'"${out}"
            ping_lab "datagram socket without CAP_NET_RAW, IPv6, -I ::1" ::1 -I ::1
        fi
        ok "ping_group_range set: ping -D -O -i 0.2 -W 1 over ICMP datagram sockets without CAP_NET_RAW, -I address and -I lo"
    else
        ping_lab "datagram socket, -I 127.0.0.1" 127.0.0.1 -I 127.0.0.1
        ping_lab "datagram socket, -I lo" 127.0.0.1 -I lo
        ok "ping_group_range set: ping -D -O -i 0.2 -W 1 over ICMP datagram sockets, -I address and -I lo"
        skip "no setpriv: not pinging without CAP_NET_RAW"
    fi

    # -O and -W: with echo requests ignored, every request is reported as unanswered.
    local ign=/proc/sys/net/ipv4/icmp_echo_ignore_all
    if echo 1 > "${ign}" 2>/dev/null; then
        local rc=0
        out="$(${RUN[@]+"${RUN[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/ping" -D -O -i 0.2 -W 1 -c 3 127.0.0.1 2>&1)" || rc=$?
        echo 0 > "${ign}"
        (( rc == 1 )) || fail "ping with no replies exited ${rc}, not 1:"$'\n'"${out}"
        local seq
        for seq in 1 2; do
            grep -Eq "^\[[0-9]+\.[0-9]{6}\] no answer yet for icmp_seq=${seq}$" <<<"${out}" \
                || fail "-O did not report icmp_seq=${seq} as unanswered:"$'\n'"${out}"
        done
        grep -q '^3 packets transmitted, 0 received, 100% packet loss' <<<"${out}" \
            || fail "ping with no replies: unexpected statistics:"$'\n'"${out}"
        ok "-O reports unanswered requests, timestamped, and ping exits 1"
    else
        skip "cannot set icmp_echo_ignore_all in the namespace: -O not checked"
    fi

    # ping4 and ping6 (links to ping): one address family each, from the name.
    PING=ping4
    ping_lab "ping4" 127.0.0.1 -v
    if [[ "$(socktype_of sock4)" != SOCK_DGRAM ]] || ! grep -q 'sock6\.fd: -1 ' <<<"${out}"; then
        fail "ping4 did not open an IPv4 socket only:"$'\n'"${out}"
    fi
    refused "ping4 ::1" 'Address family for hostname not supported' \
        ${RUN[@]+"${RUN[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/ping4" -c 1 -W 1 ::1
    if (( v6 )); then
        PING=ping6
        ping_lab "ping6" ::1 -v
        if [[ "$(socktype_of sock6)" != SOCK_DGRAM ]] || ! grep -q 'sock4\.fd: -1 ' <<<"${out}"; then
            fail "ping6 did not open an IPv6 socket only:"$'\n'"${out}"
        fi
        refused "ping6 127.0.0.1" 'Address family for hostname not supported' \
            ${RUN[@]+"${RUN[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/ping6" -c 1 -W 1 127.0.0.1
    fi
    PING=ping
    ok "ping4 pings over IPv4 only$( (( v6 )) && echo ', ping6 over IPv6 only')"

    # ping's interval limits go by the real user ID: root has none, with
    # CAP_NET_RAW or without it.
    local as
    for as in root "root without CAP_NET_RAW"; do
        RUN=()
        if [[ "${as}" != root ]]; then
            (( ${#nr[@]} )) || continue
            RUN=(${nr[@]+"${nr[@]}"})
        fi
        rc=0
        out="$(${RUN[@]+"${RUN[@]}"} env -u LD_LIBRARY_PATH "${M}/bin/ping" -i 0.001 -c 3 -q 127.0.0.1 2>&1)" || rc=$?
        if (( rc != 0 )) || ! grep -q '^3 packets transmitted, 3 received' <<<"${out}"; then
            fail "${as}: ping -i 0.001 exited ${rc}:"$'\n'"${out}"
        fi
    done
    ok "root may ping at -i 0.001$( (( ${#nr[@]} )) && echo ', with CAP_NET_RAW and without')"

    # A user other than root, with no capabilities: a nested user namespace that
    # maps this one's root (so our own uid and gid) to uid and gid 1.  The
    # ping_group_range set above covers that group, so ping gets an ICMP
    # datagram socket, and its limits for users apply: -i at least 0.002 (so -f
    # needs -i), 1 s for broadcast or multicast, -l at most 3.
    local user=(unshare --user --map-user=1 --map-group=1 --)
    if "${user[@]}" true 2>/dev/null && [[ "$("${user[@]}" id -u)" == 1 ]] \
        && [[ "$("${user[@]}" sed -n 's/^CapEff:[[:space:]]*//p' /proc/self/status)" =~ ^0+$ ]]; then
        RUN=("${user[@]}")
        ping_lab "uid 1" 127.0.0.1 -v
        [[ "$(socktype_of sock4)" == SOCK_DGRAM ]] || fail "uid 1 did not ping over an ICMP datagram socket:"$'\n'"${out}"
        ping_lab "uid 1, -I lo" 127.0.0.1 -I lo
        if (( v6 )); then
            ping_lab "uid 1, IPv6, -I ::1" ::1 -I ::1
        fi
        local ping1=("${user[@]}" env -u LD_LIBRARY_PATH "${M}/bin/ping")
        rc=0
        out="$("${ping1[@]}" -i 0.002 -c 3 -q 127.0.0.1 2>&1)" || rc=$?
        if (( rc != 0 )) || ! grep -q '^3 packets transmitted, 3 received' <<<"${out}"; then
            fail "uid 1: ping -i 0.002 exited ${rc}:"$'\n'"${out}"
        fi
        local lim='minimal interval for user must be >= 2 ms'
        refused "uid 1, -i 0.001" "${lim}" "${ping1[@]}" -i 0.001 -c 1 127.0.0.1
        refused "uid 1, -f" "${lim}" "${ping1[@]}" -f -c 1 127.0.0.1
        refused "uid 1, multicast at -i 0.2" 'minimal interval for broadcast ping for user must be >= 1000 ms' \
            "${ping1[@]}" -I 127.0.0.1 -i 0.2 -c 1 224.0.0.1
        refused "uid 1, -l 4" 'cannot set preload to value greater than 3' "${ping1[@]}" -l 4 -c 1 127.0.0.1
        RUN=()
        ok "as uid 1 without capabilities: the lab's ping works, and -i 0.002 does; -i 0.001, -f, multicast below -i 1 and -l 4 are refused"
    else
        RUN=()
        skip "no nested user namespace as uid 1 (unshare --map-user): ping not run as a user other than root"
    fi

    # tracepath: plain UDP probes, no privilege needed.
    local rc=0
    out="$(env -u LD_LIBRARY_PATH "${M}/bin/tracepath" -n 127.0.0.1 2>&1)" || rc=$?
    (( rc == 0 )) || fail "tracepath -n 127.0.0.1 exited ${rc}:"$'\n'"${out}"
    grep -Eq '^ 1: +127\.0\.0\.1 +[0-9.]+ms reached$' <<<"${out}" || fail "tracepath did not reach 127.0.0.1:"$'\n'"${out}"
    grep -Eq 'Resume: pmtu [0-9]+ hops 1 back 1' <<<"${out}" || fail "tracepath: no summary:"$'\n'"${out}"
    ok "tracepath -n 127.0.0.1 reaches it in one hop"

    # arping: lo has no ARP.  A TAP interface does: ${T}/arp-responder.py gives it
    # 192.0.2.1/24 and answers ARP for 192.0.2.2 from its end.
    rc=0
    out="$(env -u LD_LIBRARY_PATH "${M}/bin/arping" -c 1 -w 1 -I lo 127.0.0.1 2>&1)" || rc=$?
    if (( rc != 2 )) || ! grep -q 'Interface "lo" is not ARPable' <<<"${out}"; then
        fail "arping -I lo: exit ${rc}:"$'\n'"${out}"
    fi
    if [[ -c /dev/net/tun ]]; then
        "${py[@]}" "${T}/arp-responder.py" cvcarp0 192.0.2.1 192.0.2.2 02:00:5e:00:53:02 "${T}/arp-ready" \
            > "${T}/arp-responder.log" 2>&1 &
        RPID=$!
        local _
        for _ in $(seq 50); do
            [[ -e "${T}/arp-ready" ]] && break
            kill -0 "${RPID}" 2>/dev/null || break
            sleep 0.1
        done
        if [[ -e "${T}/arp-ready" ]]; then
            rc=0
            out="$(env -u LD_LIBRARY_PATH "${M}/bin/arping" -c 2 -w 5 -I cvcarp0 192.0.2.2 2>&1)" || rc=$?
            kill "${RPID}" 2>/dev/null || true
            wait "${RPID}" 2>/dev/null || true
            RPID=""
            (( rc == 0 )) || fail "arping -I cvcarp0 192.0.2.2 exited ${rc}:"$'\n'"${out}"$'\n'"$(cat "${T}/arp-responder.log")"
            grep -q '^ARPING 192\.0\.2\.2 from 192\.0\.2\.1 cvcarp0$' <<<"${out}" || fail "arping: unexpected header:"$'\n'"${out}"
            [[ "$(grep -c '^Unicast reply from 192\.0\.2\.2 \[02:00:5E:00:53:02\]' <<<"${out}")" == 2 ]] \
                || fail "arping: not two replies from 02:00:5E:00:53:02:"$'\n'"${out}"
            grep -q '^Received 2 response(s)' <<<"${out}" || fail "arping: not 2 responses:"$'\n'"${out}"
            ok "arping sends ARP requests on a TAP interface and reads the replies"
        else
            kill "${RPID}" 2>/dev/null || true
            wait "${RPID}" 2>/dev/null || true
            RPID=""
            skip "could not set up a TAP interface in the namespace ($(tr '\n' ' ' < "${T}/arp-responder.log")): arping checked on lo only"
        fi
    else
        skip "no /dev/net/tun: arping checked on lo only"
    fi
}

if [[ "${1:-}" == __netns ]]; then
    in_netns "$2" "$3"
    exit 0
fi

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
P="${CVC_INSTALL_DIR%/}"
echo "-- iputils test (${CVC_PLATFORM:-linux}) --"

TOOLS=(ping tracepath arping)
for b in "${TOOLS[@]}"; do
    [[ -x "${P}/bin/${b}" && ! -L "${P}/bin/${b}" ]] || fail "bin/${b} missing"
    test -s "${P}/share/man/man8/${b}.8" || fail "share/man/man8/${b}.8 missing"
done
for f in 4 6; do
    [[ -L "${P}/bin/ping${f}" && "$(readlink "${P}/bin/ping${f}")" == ping ]] \
        || fail "bin/ping${f} is not a link to ping"
    [[ -L "${P}/share/man/man8/ping${f}.8" && "$(readlink "${P}/share/man/man8/ping${f}.8")" == ping.8 ]] \
        || fail "share/man/man8/ping${f}.8 is not a link to ping.8"
done
for l in LICENSE LICENSE.BSD3 LICENSE.GPL2; do
    test -s "${P}/share/licenses/iputils/${l}" || fail "share/licenses/iputils/${l} missing"
done
ok "${TOOLS[*]}, ping4 and ping6 (links to ping), their man pages and the licence texts present"

# No setuid bit or capabilities, checked on the files as installed: the copy
# below is made with cp -Rp, which keeps the mode but not extended attributes,
# so it would lose a security.capability.
for b in "${TOOLS[@]}"; do
    f="${P}/bin/${b}"
    [[ -u "${f}" || -g "${f}" ]] && fail "bin/${b} is setuid or setgid"
    if command -v getcap >/dev/null 2>&1; then
        [[ -z "$(getcap "${f}" 2>/dev/null)" ]] || fail "bin/${b} has file capabilities: $(getcap "${f}")"
    fi
done
if command -v getcap >/dev/null 2>&1; then
    ok "no setuid bit or file capabilities"
else
    ok "no setuid bit"
    skip "no getcap: file capabilities not checked here (build.sh checks them where getcap exists)"
fi

# Everything below runs from a copy of the prefix at another path, so nothing can
# come from the directory the package was built in.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
M="${T}/moved"

for b in "${TOOLS[@]}"; do
    v="$(env -u LD_LIBRARY_PATH "${M}/bin/${b}" -V 2>&1)" || fail "${b} -V: ${v}"
    [[ "${v}" == "${b} from iputils 20250605"$'\n'"libcap: no, IDN: no, NLS: no, "* ]] \
        || fail "${b} -V says:"$'\n'"${v}"
done
ok "${TOOLS[*]} -V: iputils 20250605, without libcap, IDN or NLS"

for b in "${TOOLS[@]}"; do
    f="${M}/bin/${b}"
    needed="$(readelf -d "${f}" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p')"
    for n in ${needed}; do
        case "${n}" in
            libc.so.*|libm.so.*|libresolv.so.*|ld-linux*.so.*) ;;
            *) fail "bin/${b} needs ${n}" ;;
        esac
    done
    # Each library the loader picks is the OS's.
    while read -r lib path; do
        case "${path}" in
            /lib/*|/lib64/*|/usr/lib/*|/usr/lib64/*) ;;
            *) fail "bin/${b} loads ${lib} from '${path}'" ;;
        esac
    done < <(env -u LD_LIBRARY_PATH ldd "${f}" | sed -n 's/^[[:space:]]*\([^ ]*\) => \([^ ]*\) .*/\1 \2/p')
done
ok "the tools load only the C library"

# ping's usage lists the lab's options.
h="$(env -u LD_LIBRARY_PATH "${M}/bin/ping" -h 2>&1)" || true
for opt in '-D                 print timestamps' '-O                 report outstanding replies' \
           '-i <interval>' '-W <timeout>' '-I <interface>     either interface name or address'; do
    grep -q -F -e "${opt}" <<<"${h}" || fail "ping -h does not list '${opt}'"
done
ok "ping -h lists -D, -O, -i, -W and -I"

cat > "${T}/ifup.py" <<'PY'
# Set IFF_UP on the interface named by argv[1] (SIOCGIFFLAGS, SIOCSIFFLAGS).
import fcntl, socket, struct, sys
name = sys.argv[1].encode()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
flags = struct.unpack("16sH14s", fcntl.ioctl(s, 0x8913, struct.pack("16sH14s", name, 0, b"")))[1]
fcntl.ioctl(s, 0x8914, struct.pack("16sH14s", name, flags | 0x1, b""))
PY
cat > "${T}/arp-responder.py" <<'PY'
# Create TAP interface argv[1] with address argv[2]/24, bring it up, touch argv[5],
# and answer every ARP request for argv[3] from MAC argv[4] until killed.
import fcntl, os, socket, struct, sys
name, local, peer, mac, ready = sys.argv[1:6]
TUNSETIFF, IFF_TAP, IFF_NO_PI = 0x400454CA, 0x0002, 0x1000
fd = os.open("/dev/net/tun", os.O_RDWR)
fcntl.ioctl(fd, TUNSETIFF, struct.pack("16sH22s", name.encode(), IFF_TAP | IFF_NO_PI, b""))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
def sin(addr):
    return struct.pack("16sH2s4s8s", name.encode(), socket.AF_INET, b"", socket.inet_aton(addr), b"")
fcntl.ioctl(s, 0x8916, sin(local))            # SIOCSIFADDR
fcntl.ioctl(s, 0x891C, sin("255.255.255.0"))  # SIOCSIFNETMASK
flags = struct.unpack("16sH14s", fcntl.ioctl(s, 0x8913, struct.pack("16sH14s", name.encode(), 0, b"")))[1]
fcntl.ioctl(s, 0x8914, struct.pack("16sH14s", name.encode(), flags | 0x1, b""))
open(ready, "w").close()
hw = bytes.fromhex(mac.replace(":", ""))
want = socket.inet_aton(peer)
while True:
    frame = os.read(fd, 65536)
    if len(frame) < 42 or frame[12:14] != b"\x08\x06":
        continue
    htype, ptype, hlen, plen, op = struct.unpack("!HHBBH", frame[14:22])
    sha, spa, tpa = frame[22:28], frame[28:32], frame[38:42]
    if (htype, ptype, hlen, plen, op) != (1, 0x0800, 6, 4, 1) or tpa != want:
        continue
    arp = struct.pack("!HHBBH", 1, 0x0800, 6, 4, 2) + hw + want + sha + spa
    os.write(fd, sha + hw + b"\x08\x06" + arp)
    print("answered ARP from", socket.inet_ntoa(spa), flush=True)
PY

# The live checks.  unshare -rn gives a namespace with only a loopback (down),
# none of the host's interfaces, so nothing here leaves it.  It is used when this
# host lets it bring that loopback up: where unprivileged user namespaces are
# refused (a container's seccomp filter) or left without capabilities (AppArmor's
# userns restriction), the checks fall back to the host's loopback.
if command -v python3 >/dev/null 2>&1 && unshare -rn python3 -I "${T}/ifup.py" lo 2>/dev/null; then
    echo "  (live checks in a user and network namespace of their own)"
    unshare -rn bash "${BASH_SOURCE[0]}" __netns "${M}" "${T}"
else
    echo "  (no network namespace of the test's own: live checks on the host's loopback)"
    rc=0
    out="$(env -u LD_LIBRARY_PATH "${M}/bin/tracepath" -n 127.0.0.1 2>&1)" || rc=$?
    if (( rc != 0 )) || ! grep -Eq '^ 1: +127\.0\.0\.1 .*reached$' <<<"${out}"; then
        fail "tracepath -n 127.0.0.1 (exit ${rc}):"$'\n'"${out}"
    fi
    ok "tracepath -n 127.0.0.1 reaches it"
    # ping opens an ICMP datagram socket when one of our groups is inside
    # ping_group_range, and a raw one with CAP_NET_RAW (bit 13 of CapEff).
    # Inside a user namespace, a range of unmapped groups reads as the overflow
    # group twice, which is no range at all.
    read -r lo hi < /proc/sys/net/ipv4/ping_group_range || { lo=1; hi=0; }
    overflow="$(cat /proc/sys/kernel/overflowgid 2>/dev/null || echo 65534)"
    [[ "${lo}" == "${overflow}" && "${hi}" == "${overflow}" ]] && { lo=1; hi=0; }
    capeff="$(sed -n 's/^CapEff:[[:space:]]*//p' /proc/self/status)"
    why=""
    for g in $(id -G); do
        (( g >= lo && g <= hi )) && why="group ${g} in ping_group_range"
    done
    (( (16#${capeff:-0} >> 13) & 1 )) && why="CAP_NET_RAW"
    if [[ -n "${why}" ]]; then
        ping_lab "host loopback" 127.0.0.1
        ping_lab "host loopback, -I 127.0.0.1" 127.0.0.1 -I 127.0.0.1
        ok "ping -D -O -i 0.2 -W 1 127.0.0.1 on the host's loopback (${why})"
        if [[ "$(id -u)" != 0 ]]; then
            refused "host loopback, -i 0.001" 'minimal interval for user must be >= 2 ms' \
                env -u LD_LIBRARY_PATH "${M}/bin/ping" -i 0.001 -c 1 127.0.0.1
            ok "as uid $(id -u), ping -i 0.001 is refused"
        fi
    else
        rc=0
        out="$(env -u LD_LIBRARY_PATH "${M}/bin/ping" -c 1 -W 1 127.0.0.1 2>&1)" || rc=$?
        if (( rc != 2 )) || ! grep -q 'socket: Operation not permitted' <<<"${out}"; then
            fail "ping without permission: exit ${rc}:"$'\n'"${out}"
        fi
        skip "this user may not ping here (ping_group_range ${lo} ${hi}, no CAP_NET_RAW): ping refused as expected, not run"
    fi
fi

echo "-- iputils test passed --"
