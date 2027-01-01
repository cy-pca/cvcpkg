#!/usr/bin/env bash
# recipes/netcat-openbsd/test.sh — check the installed nc by running it, from a copy
# of the install tree (with the prefix's libbsd and libmd) moved to another path, with
# LD_LIBRARY_PATH cleared, over loopback and Unix-domain sockets only:
#   - nc -h names Debian's 1.239-1 patchlevel and lists Debian's options (-C, -q,
#     -b, -Z) and no TLS ones; bin/netcat is the same program; ldd finds libbsd.so.0
#     and libmd.so.0 in the moved copy, not the host's libbsd0/libmd0;
#   - TCP on 127.0.0.1: 64 KiB of random bytes and all 256 byte values arrive
#     unchanged (-N, -n, -v), a request and a reply cross in both directions, -C
#     turns line feeds into CRLF, -q 1 ends a client whose peer never closes, -s/-p
#     set the client's source address and port and -s/-p the listener's address
#     and port, -k serves three clients one after another on the one listening
#     socket it opened first (Debian's patch), -z reports an open
#     port (0) and a closed one (1), a list of ports is scanned one by one (-zv),
#     and a connection to a closed port fails;
#   - UDP on 127.0.0.1 (-u -l, -q 1); a Unix-domain stream socket (-U) and an
#     abstract one (-U @name, Debian's patch); TCP on ::1 where the host has it;
#   - the proxy client (socks.c) against fake proxies nc itself plays: SOCKS5
#     (-X 5) with a domain name and HTTP CONNECT (-X connect), each checked byte
#     for byte on the proxy side, with the data behind the handshake arriving.
# Every port is a random one above 20000, retried if taken; nothing leaves the host.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
D="${CVC_DEPS_PREFIX:-${P}}"
D="${D%/}"
echo "-- netcat-openbsd test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

test -x "${P}/bin/nc" || fail "bin/nc missing"
[[ -L "${P}/bin/netcat" && "$(readlink "${P}/bin/netcat")" == nc ]] || fail "bin/netcat is not a link to nc"
test -s "${P}/share/man/man1/nc.1" || fail "share/man/man1/nc.1 missing"
[[ -L "${P}/share/man/man1/netcat.1" && "$(readlink "${P}/share/man/man1/netcat.1")" == nc.1 ]] \
    || fail "share/man/man1/netcat.1 is not a link to nc.1"
for _want in 'Eric Jackson' 'Files: debian/*' 'Guilhem Moulin'; do
    grep -q -F "${_want}" "${P}/share/licenses/netcat-openbsd/COPYRIGHT" 2>/dev/null \
        || fail "share/licenses/netcat-openbsd/COPYRIGHT missing or without '${_want}' (netcat.c's and debian/copyright's notices)"
done
ok "bin/nc, bin/netcat, nc(1) and the licence notices (upstream's and Debian's) present"

T="$(mktemp -d)"
SD=""
cleanup() {
    local j
    for j in $(jobs -p); do kill "${j}" 2>/dev/null || true; done
    wait 2>/dev/null || true
    rm -rf "${T}"
    [[ -z "${SD}" ]] || rm -rf "${SD}"
}
trap cleanup EXIT
mkdir -p "${T}/stage/lib"
cp -Rp "${P}/." "${T}/stage/"
# libbsd and libmd, as a consumer's prefix holds them (a static build needs neither).
if compgen -G "${D}/lib/libbsd.so*" >/dev/null; then
    cp -Pp "${D}"/lib/libbsd.so* "${T}/stage/lib/"
    cp -Pp "${D}"/lib/libmd.so* "${T}/stage/lib/" 2>/dev/null || true
fi
mv "${T}/stage" "${T}/moved"
M="${T}/moved"
NC="${M}/bin/nc"
nc_() { env -u LD_LIBRARY_PATH "${NC}" "$@"; }
# Reads come from files and here-strings: with pipefail, `nc -h | grep -q` fails
# when grep stops early.

h="$(nc_ -h 2>&1)" || fail "nc -h exited $?: ${h}"
head -1 <<<"${h}" | grep -q -x -F 'OpenBSD netcat (Debian patchlevel 1.239-1)' \
    || fail "nc -h does not start with 'OpenBSD netcat (Debian patchlevel 1.239-1)':"$'\n'"${h}"
for o in '-C[[:space:]]+Send CRLF' '-q secs[[:space:]]+quit after EOF' '-b[[:space:]]+Allow broadcast' \
         '-Z[[:space:]]+DCCP mode' '-N[[:space:]]+Shutdown the network socket' \
         '-k[[:space:]]+Keep inbound sockets' '-U[[:space:]]+Use UNIX domain socket' \
         '-X proto[[:space:]]+Proxy protocol'; do
    grep -q -E -- "^[[:space:]]+${o}" <<<"${h}" || fail "nc -h does not list ${o%%\[*}"
done
if grep -q -i -E 'tls|cafile|certfile|keyfile' <<<"${h}"; then
    fail "nc -h lists TLS options (Debian builds without TLS)"
fi
h2="$(env -u LD_LIBRARY_PATH "${M}/bin/netcat" -h 2>&1)" || fail "netcat -h exited $?"
[[ "${h2}" == "${h}" ]] || fail "bin/netcat -h differs from bin/nc -h"
ok "nc -h: Debian patchlevel 1.239-1, Debian's options, no TLS; netcat is nc"

_dyn="$(readelf -d "${NC}")"
if grep -q '(NEEDED).*\[libbsd\.so\.0\]' <<<"${_dyn}"; then
    l="$(env -u LD_LIBRARY_PATH ldd "${NC}")"
    mlib="$(cd "${M}/lib" && pwd -P)"
    for lib in libbsd.so.0 libmd.so.0; do
        p="$(awk -v n="${lib}" '$1 == n { print $3 }' <<<"${l}")"
        [[ -n "${p}" && "$(readlink -f "${p}")" == "${mlib}"/* ]] \
            || fail "${lib} resolves to '${p:-nothing}', not the moved copy's lib/:"$'\n'"${l}"
    done
    ok "nc loads libbsd.so.0 and libmd.so.0 from the moved copy"
else
    grep -q '(NEEDED).*\[lib\(bsd\|md\)\.' <<<"${_dyn}" && fail "a static nc needs a shared libbsd or libmd"
    ok "nc is linked with libbsd.a (static build)"
fi

# ---- helpers ----------------------------------------------------------------
rand_port() { echo $(( 20000 + (RANDOM * 32768 + RANDOM) % 40000 )); }

# wait_for FILE REGEX PID: 0 once FILE has a line matching REGEX, 1 if PID exits
# first or 10 s pass.
wait_for() {
    local i
    for (( i = 0; i < 200; i++ )); do
        grep -q -E -- "$2" "$1" 2>/dev/null && return 0
        kill -0 "$3" 2>/dev/null || { grep -q -E -- "$2" "$1" 2>/dev/null; return; }
        sleep 0.05
    done
    return 1
}

# serve NAME STDIN ARGS...: run `nc -v ARGS PORT` in the background on a free
# random port, once it says it is listening (or bound, for UDP).  Sets PORT and
# PID; its stdout goes to $T/NAME.out, its stderr to $T/NAME.err.
serve() {
    local name="$1" in="$2" try
    shift 2
    for (( try = 0; try < 20; try++ )); do
        PORT="$(rand_port)"
        env -u LD_LIBRARY_PATH "${NC}" -v "$@" "${PORT}" <"${in}" >"${T}/${name}.out" 2>"${T}/${name}.err" &
        PID=$!
        if wait_for "${T}/${name}.err" '^(Listening|Bound) on ' "${PID}"; then return 0; fi
        kill "${PID}" 2>/dev/null || true
        wait "${PID}" 2>/dev/null || true
    done
    fail "${name}: no listener came up: $(cat "${T}/${name}.err")"
}

# serve_unix NAME STDIN PATH ARGS...: the same for a Unix-domain socket at PATH.
serve_unix() {
    local name="$1" in="$2" path="$3"
    shift 3
    env -u LD_LIBRARY_PATH "${NC}" -v "$@" "${path}" <"${in}" >"${T}/${name}.out" 2>"${T}/${name}.err" &
    PID=$!
    wait_for "${T}/${name}.err" '^(Listening|Bound) on ' "${PID}" \
        || fail "${name}: no listener came up on ${path}: $(cat "${T}/${name}.err")"
}

# finish PID NAME: the listener must exit by itself, with status 0, within 10 s.
finish() {
    local i rc=0
    for (( i = 0; i < 200; i++ )); do
        if ! kill -0 "$1" 2>/dev/null; then
            wait "$1" || rc=$?
            (( rc == 0 )) || fail "$2: the listener exited ${rc}: $(cat "${T}/$2.err")"
            return 0
        fi
        sleep 0.05
    done
    kill "$1" 2>/dev/null || true
    fail "$2: the listener did not exit"
}

# stop PID: end a listener that stays up (-k, UDP).
stop() { kill "$1" 2>/dev/null || true; wait "$1" 2>/dev/null || true; }

# sockets PID: the sockets PID has open, as /proc names them (socket:[inode]),
# one per line, sorted.
sockets() {
    local f
    for f in /proc/"$1"/fd/*; do readlink "${f}" 2>/dev/null || true; done | grep '^socket:' | sort || true
}

# same_sockets PID WANT: wait up to 10 s for PID's open sockets to be WANT.
same_sockets() {
    local i
    for (( i = 0; i < 200; i++ )); do
        [[ "$(sockets "$1")" == "$2" ]] && return 0
        sleep 0.05
    done
    return 1
}

# lines_in FILE N: wait up to 10 s for FILE to hold N lines.
lines_in() {
    local i
    for (( i = 0; i < 200; i++ )); do
        [[ -f "$1" && "$(wc -l <"$1")" -ge "$2" ]] && return 0
        sleep 0.05
    done
    return 1
}

client() { timeout 10 env -u LD_LIBRARY_PATH "${NC}" "$@"; }

# ---- TCP on 127.0.0.1 ----------------------------------------------------------
head -c 65536 /dev/urandom >"${T}/blob"
# shellcheck disable=SC2059  # the format is each byte's octal escape
for i in $(seq 0 255); do printf "\\$(printf '%03o' "${i}")"; done >>"${T}/blob"

serve tcp4 /dev/null -n -l 127.0.0.1
client -N 127.0.0.1 "${PORT}" <"${T}/blob" >"${T}/tcp4.client" 2>&1 || fail "tcp4: the client exited $?: $(cat "${T}/tcp4.client")"
finish "${PID}" tcp4
cmp -s "${T}/blob" "${T}/tcp4.out" || fail "tcp4: the listener received other bytes than were sent"
grep -q -E '^Connection received on 127\.0\.0\.1 [0-9]+$' "${T}/tcp4.err" \
    || fail "tcp4: no 'Connection received on 127.0.0.1 <port>' from -v -n: $(cat "${T}/tcp4.err")"
CLOSED="${PORT}"    # nothing listens there any more
ok "TCP: $(wc -c <"${T}/blob") bytes (random, and every byte value) arrive unchanged"

printf 'request from the client\n' >"${T}/req"
printf 'reply from the listener\n' >"${T}/rep"
serve rr "${T}/rep" -n -l 127.0.0.1
client -N 127.0.0.1 "${PORT}" <"${T}/req" >"${T}/rr.client" || fail "rr: the client exited $?"
finish "${PID}" rr
cmp -s "${T}/req" "${T}/rr.out" || fail "rr: the listener got '$(cat "${T}/rr.out")'"
cmp -s "${T}/rep" "${T}/rr.client" || fail "rr: the client got '$(cat "${T}/rr.client")'"
ok "TCP: a request and its reply cross in both directions"

printf 'first line\nsecond line\n' >"${T}/lf"
printf 'first line\r\nsecond line\r\n' >"${T}/crlf"
serve crlf /dev/null -n -l 127.0.0.1
client -C -N 127.0.0.1 "${PORT}" <"${T}/lf" || fail "crlf: the client exited $?"
finish "${PID}" crlf
cmp -s "${T}/crlf" "${T}/crlf.out" || fail "-C: the listener got $(od -c "${T}/crlf.out" | head -3)"
ok "-C sends CRLF line endings"

# Without -q or -N neither side would ever close: the listener's stdin is empty but
# it waits for the client's EOF, and the client waits for the listener's.
serve quit /dev/null -n -l 127.0.0.1
rc=0
printf 'quit timer\n' | client -q 1 127.0.0.1 "${PORT}" || rc=$?
(( rc == 0 )) || fail "-q 1: the client exited ${rc} (124: it did not quit)"
finish "${PID}" quit
[[ "$(cat "${T}/quit.out")" == "quit timer" ]] || fail "-q: the listener got '$(cat "${T}/quit.out")'"
ok "-q 1 quits a second after EOF on stdin"

# -s/-p on the listener (Debian's use-flags-to-specify-listen-address), and on the
# client: the listener reports the client's chosen source port.
serve src /dev/null -n -l -s 127.0.0.1 -p
for (( try = 0; try < 10; try++ )); do
    SPORT="$(rand_port)"
    rc=0
    printf 'from a chosen port\n' | client -N -s 127.0.0.1 -p "${SPORT}" 127.0.0.1 "${PORT}" \
        2>"${T}/src.client" || rc=$?
    (( rc == 0 )) && break
    grep -q 'Address already in use' "${T}/src.client" || fail "-s/-p: the client exited ${rc}: $(cat "${T}/src.client")"
done
(( rc == 0 )) || fail "-s/-p: no free source port"
finish "${PID}" src
grep -q -x -F "Connection received on 127.0.0.1 ${SPORT}" "${T}/src.err" \
    || fail "-p: the listener did not see source port ${SPORT}: $(cat "${T}/src.err")"
[[ "$(cat "${T}/src.out")" == "from a chosen port" ]] || fail "-s/-p: the listener got '$(cat "${T}/src.out")'"
ok "-s/-p choose the listener's address and port, and the client's"

# -k keeps one listening socket for the listener's life: Debian's
# serialized-handling-multiple-clients.patch opens it once, before the accept
# loop, where upstream's loop closes it and opens another before each client
# (the gap OpenBSD-current's netcat.c 1.243 narrows).  After each client the
# listener must hold that same socket, and only it.
serve keep /dev/null -n -k -l 127.0.0.1
lsock="$(sockets "${PID}")"
[[ "${lsock}" == socket:\[*\] && "${lsock}" != *$'\n'* ]] \
    || fail "-k: the listener does not hold exactly one socket: '${lsock}'"
n=0
for w in one two three; do
    printf '%s\n' "${w}" | client -N 127.0.0.1 "${PORT}" || fail "-k: client '${w}' exited $?"
    n=$(( n + 1 ))
    lines_in "${T}/keep.out" "${n}" || fail "-k: the listener did not take client '${w}'"
    same_sockets "${PID}" "${lsock}" \
        || fail "-k: after client '${w}' the listener holds '$(sockets "${PID}")', not its first socket ${lsock}"
done
kill -0 "${PID}" 2>/dev/null || fail "-k: the listener exited after its clients"
[[ "$(cat "${T}/keep.out")" == $'one\ntwo\nthree' ]] || fail "-k: the listener got '$(cat "${T}/keep.out")'"
ok "-k serves three clients one after another on one listening socket (${lsock}) and keeps listening"

# -z while the -k listener is up: its port is open, CLOSED is not.
client -z 127.0.0.1 "${PORT}" >"${T}/z-open" 2>&1 || fail "-z: the open port ${PORT} reported closed ($?): $(cat "${T}/z-open")"
rc=0
client -z 127.0.0.1 "${CLOSED}" >"${T}/z-closed" 2>&1 || rc=$?
(( rc == 1 )) || fail "-z: the closed port ${CLOSED} gave exit status ${rc}, not 1"
rc=0
client -zv -n 127.0.0.1 "${CLOSED}" "${PORT}" >"${T}/scan" 2>&1 || rc=$?
(( rc == 0 )) || fail "-zv with a port list exited ${rc}: $(cat "${T}/scan")"
grep -q -x -F "Connection to 127.0.0.1 ${PORT} port [tcp/*] succeeded!" "${T}/scan" \
    || fail "-zv: no 'succeeded' line for ${PORT}: $(cat "${T}/scan")"
grep -q -F "connect to 127.0.0.1 port ${CLOSED} (tcp) failed: Connection refused" "${T}/scan" \
    || fail "-zv: no 'Connection refused' line for ${CLOSED}: $(cat "${T}/scan")"
stop "${PID}"
rc=0
client 127.0.0.1 "${CLOSED}" </dev/null >"${T}/refused" 2>&1 || rc=$?
(( rc == 1 )) || fail "a connection to a closed port exited ${rc}, not 1"
ok "-z tells an open port from a closed one; -zv scans a list of ports; refused connections fail"

# ---- UDP on 127.0.0.1 ---------------------------------------------------------
serve udp /dev/null -n -u -l 127.0.0.1
printf 'one datagram\n' | client -u -q 1 127.0.0.1 "${PORT}" || fail "udp: the client exited $?"
lines_in "${T}/udp.out" 1 || fail "udp: no datagram arrived: $(cat "${T}/udp.err")"
stop "${PID}"
[[ "$(cat "${T}/udp.out")" == "one datagram" ]] || fail "udp: the listener got '$(cat "${T}/udp.out")'"
ok "UDP: a datagram arrives"

# ---- Unix-domain sockets ---------------------------------------------------------
S="${T}/u.sock"
if (( ${#S} > 100 )); then SD="$(mktemp -d /tmp/nc.XXXXXX)"; S="${SD}/u.sock"; fi
serve_unix unix /dev/null "${S}" -l -U
client -N -U "${S}" <"${T}/blob" || fail "unix: the client exited $?"
finish "${PID}" unix
cmp -s "${T}/blob" "${T}/unix.out" || fail "unix: the listener received other bytes than were sent"
test -S "${S}" || fail "unix: ${S} is not a socket"
A="@cvcpkg-nc-test-$$-${RANDOM}"
serve_unix abstract /dev/null "${A}" -l -U
client -N -U "${A}" <"${T}/req" || fail "abstract: the client exited $?"
finish "${PID}" abstract
cmp -s "${T}/req" "${T}/abstract.out" || fail "abstract: the listener got '$(cat "${T}/abstract.out")'"
ok "Unix-domain stream sockets, by path and abstract (${A})"

# ---- TCP on ::1 -------------------------------------------------------------------
if [[ -r /proc/net/if_inet6 ]] && grep -q '^0\{31\}1 ' /proc/net/if_inet6 \
    && [[ "$(cat /proc/sys/net/ipv6/conf/lo/disable_ipv6 2>/dev/null || echo 1)" == 0 ]]; then
    serve tcp6 /dev/null -6 -n -l ::1
    client -6 -N ::1 "${PORT}" <"${T}/blob" || fail "tcp6: the client exited $?"
    finish "${PID}" tcp6
    cmp -s "${T}/blob" "${T}/tcp6.out" || fail "tcp6: the listener received other bytes than were sent"
    ok "TCP on ::1"
else
    echo "  SKIP: TCP on ::1 (this host's lo has no IPv6 address)"
fi

# ---- proxies (socks.c), played by nc -l with a canned answer ----------------------
# SOCKS5: nc offers no authentication (05 01 00), then asks for the domain name as
# given (05 01 00 03 <len> name <port>); the answer accepts both and the listener's
# next bytes are the data behind the proxy.
TARGET=lab-target.invalid    # never resolved: SOCKS5 and CONNECT pass it to the proxy
printf '\005\000\005\000\000\001\177\000\000\001\001\273hello through socks5\n' >"${T}/socks5.answer"
printf '\005\001\000\005\001\000\003\022%s\001\273' "${TARGET}" >"${T}/socks5.expect"
serve socks5 "${T}/socks5.answer" -n -l 127.0.0.1
client -N -X 5 -x "127.0.0.1:${PORT}" "${TARGET}" 443 </dev/null >"${T}/socks5.client" \
    || fail "SOCKS5: the client exited $?"
finish "${PID}" socks5
cmp -s "${T}/socks5.expect" "${T}/socks5.out" \
    || fail "SOCKS5: the proxy got $(od -An -tx1 "${T}/socks5.out")"
[[ "$(cat "${T}/socks5.client")" == "hello through socks5" ]] \
    || fail "SOCKS5: the client got '$(cat "${T}/socks5.client")'"
printf 'HTTP/1.1 200 Connection established\r\nProxy-Agent: nc\r\n\r\nhello through connect\n' >"${T}/connect.answer"
printf 'CONNECT %s:443 HTTP/1.0\r\n\r\n' "${TARGET}" >"${T}/connect.expect"
serve connect "${T}/connect.answer" -n -l 127.0.0.1
client -N -X connect -x "127.0.0.1:${PORT}" "${TARGET}" 443 </dev/null >"${T}/connect.client" \
    || fail "CONNECT: the client exited $?"
finish "${PID}" connect
cmp -s "${T}/connect.expect" "${T}/connect.out" || fail "CONNECT: the proxy got '$(cat -A "${T}/connect.out")'"
[[ "$(cat "${T}/connect.client")" == "hello through connect" ]] \
    || fail "CONNECT: the client got '$(cat "${T}/connect.client")'"
ok "SOCKS5 (-X 5) and HTTP CONNECT (-X connect) proxies, with the data behind them"

echo "-- netcat-openbsd test passed --"
