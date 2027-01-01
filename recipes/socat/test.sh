#!/usr/bin/env bash
# recipes/socat/test.sh — run the installed socat from a copy of the prefix moved
# somewhere else, with LD_LIBRARY_PATH cleared: it is 1.8.1.3 with OpenSSL and
# without readline or libwrap; socat1 loads libssl and libcrypto from the moved
# copy; it relays a 1 MiB random file through a UNIX socket to a TCP echo
# server and back unchanged; a TLS echo works with the client verifying the
# server's certificate, and a client expecting another name is refused; EXEC
# passes data through a program; procan, filan and the helper scripts run.
# Only loopback sockets, on ports the kernel assigns, and files under one
# temporary directory are used.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- socat test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for b in socat socat1 procan filan socat-chain.sh socat-mux.sh socat-broker.sh; do
    test -x "${P}/bin/${b}" || fail "bin/${b} missing or not executable"
done
test -L "${P}/bin/socat" || fail "bin/socat is not a symlink (to socat1)"
test -s "${P}/share/man/man1/socat1.1" || fail "share/man/man1/socat1.1 missing"
ok "socat, socat1, procan, filan, the helper scripts and the man page are present"

# A copy of the prefix at another path, so nothing can come from the directory
# the package was built or installed in.  Every check reads its text from a
# here-string: with pipefail, `echo "$big" | grep -q` fails when grep stops early.
T="$(mktemp -d)"
PIDS=()
cleanup() {
    local pid
    for pid in ${PIDS[@]+"${PIDS[@]}"}; do kill "${pid}" 2>/dev/null || true; done
    for pid in ${PIDS[@]+"${PIDS[@]}"}; do wait "${pid}" 2>/dev/null || true; done
    rm -rf "${T}"
}
trap cleanup EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
if [[ -d "${CVC_DEPS_PREFIX:-}/lib" ]]; then
    # OpenSSL's libraries, as a consumer's prefix would hold them.
    mkdir -p "${T}/moved/lib"
    cp -Pp "${CVC_DEPS_PREFIX}"/lib/libssl.so* "${CVC_DEPS_PREFIX}"/lib/libcrypto.so* \
        "${T}/moved/lib/" 2>/dev/null || true
fi
M="${T}/moved"
run() { env -u LD_LIBRARY_PATH "${M}/bin/$1" "${@:2}"; }

v="$(run socat -V 2>&1)" || fail "socat -V: ${v}"
grep -q '^socat version 1\.8\.1\.3 ' <<<"${v}" || fail "socat -V does not report 1.8.1.3: ${v%%$'\n'*}"
grep -q -x -F '  #define WITH_OPENSSL 1' <<<"${v}" || fail "socat was built without OpenSSL"
for f in WITH_READLINE WITH_LIBWRAP; do
    grep -q -x -F "  #undef ${f}" <<<"${v}" || fail "socat -V does not show ${f} off"
done
echo "    $(head -n 1 <<<"${v}")"
ok "socat 1.8.1.3, with OpenSSL, without readline and libwrap"

case "${CVC_PLATFORM:-linux}" in
    linux)
        needed="$(readelf -d "${M}/bin/socat1" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort)"
        for n in ${needed}; do
            case "${n}" in
                libssl.so.3|libcrypto.so.3|libc.so.6|libm.so.6|libutil.so.1|libresolv.so.2|librt.so.1|libdl.so.2|libpthread.so.0) ;;
                *) fail "bin/socat1 needs ${n}" ;;
            esac
        done
        for lib in libssl libcrypto; do
            grep -q "^${lib}\.so\.3$" <<<"${needed}" || fail "bin/socat1 does not link ${lib}.so.3"
            resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/socat1" | sed -n "s/^[[:space:]]*${lib}\.so\.3 => \([^ ]*\).*/\1/p")"
            case "${resolved}" in
                "${M}"/*) ;;
                *) fail "bin/socat1 loads ${lib}.so.3 from '${resolved}', not the moved prefix" ;;
            esac
        done
        ok "bin/socat1 needs only glibc's libraries and libssl/libcrypto, loaded from the moved prefix"
        ;;
esac

# Start a socat in the background, logging at notice level (-d -d) to
# ${T}/<name>.log, and wait until it is listening.  Not through run(): a
# backgrounded function is a subshell, so $! would be that subshell and the
# cleanup's kill would leave socat running.  env execs socat, so $! is socat.
start() {
    local name="$1" i pid
    shift
    env -u LD_LIBRARY_PATH "${M}/bin/socat" -d -d -lf "${T}/${name}.log" "$@" &
    pid=$!
    PIDS+=("${pid}")
    for (( i = 0; i < 300; i++ )); do
        grep -q 'listening on' "${T}/${name}.log" 2>/dev/null && return 0
        kill -0 "${pid}" 2>/dev/null || fail "${name}: socat exited: $(cat "${T}/${name}.log" 2>/dev/null)"
        sleep 0.1
    done
    fail "${name}: socat is not listening after 30 s: $(cat "${T}/${name}.log" 2>/dev/null)"
}
# The port the kernel gave a listener started on port 0.
port_of() {
    local p
    p="$(sed -n 's/.*listening on AF=2 127\.0\.0\.1:\([0-9][0-9]*\).*/\1/p' "${T}/$1.log" | head -n 1)"
    [[ -n "${p}" ]] || fail "$1: no port in its log: $(cat "${T}/$1.log")"
    printf '%s' "${p}"
}

# A TCP echo server (PIPE sends back what it reads), a relay from a UNIX socket
# to it, and a client that sends 1 MiB of random bytes through the relay.
start echo TCP4-LISTEN:0,bind=127.0.0.1,reuseaddr,fork PIPE
echo_port="$(port_of echo)"
start relay "UNIX-LISTEN:${T}/relay.sock,fork" "TCP4:127.0.0.1:${echo_port}"
head -c 1048576 /dev/urandom > "${T}/blob"
timeout 120 env -u LD_LIBRARY_PATH "${M}/bin/socat" -t 60 - "UNIX-CONNECT:${T}/relay.sock" \
    < "${T}/blob" > "${T}/blob.back" || fail "the relay client failed: $(cat "${T}/relay.log")"
cmp -s "${T}/blob" "${T}/blob.back" \
    || fail "1 MiB through UNIX socket -> TCP echo came back as $(wc -c < "${T}/blob.back") different bytes"
ok "1 MiB relayed UNIX socket -> TCP 127.0.0.1:${echo_port} echo -> back, unchanged"

# TLS: a self-signed certificate for localhost from the prefix's openssl (the
# runtime dependency), an OPENSSL-LISTEN echo server, and a client that verifies
# it against that certificate.
OPENSSL_BIN="$(command -v openssl || true)"
[[ -n "${OPENSSL_BIN}" ]] || fail "no openssl program on PATH to make a test certificate"
"${OPENSSL_BIN}" req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -keyout "${T}/key.pem" -out "${T}/cert.pem" -days 2 -subj /CN=localhost \
    -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' >/dev/null 2>&1 \
    || fail "${OPENSSL_BIN} req could not make a test certificate"
cat "${T}/cert.pem" "${T}/key.pem" > "${T}/server.pem"
start tls "OPENSSL-LISTEN:0,pf=ip4,bind=127.0.0.1,reuseaddr,fork,cert=${T}/server.pem,verify=0" PIPE
tls_port="$(port_of tls)"
out="$(printf 'hello over tls\n' | timeout 60 env -u LD_LIBRARY_PATH "${M}/bin/socat" -d -d -t 30 - \
    "OPENSSL:127.0.0.1:${tls_port},cafile=${T}/cert.pem,commonname=localhost" 2>"${T}/tls-client.err")" \
    || fail "TLS client failed: $(cat "${T}/tls-client.err")"
[[ "${out}" == "hello over tls" ]] || fail "TLS echo returned '${out}'"
proto="$(sed -n 's/.* SSL proto version used: \(.*\)$/\1/p' "${T}/tls-client.err" | head -n 1)"
case "${proto}" in
    TLSv1.2|TLSv1.3) ;;
    *) fail "the TLS client reports no TLS 1.2/1.3 session: $(cat "${T}/tls-client.err")" ;;
esac
if printf 'x\n' | timeout 60 env -u LD_LIBRARY_PATH "${M}/bin/socat" -t 5 - \
        "OPENSSL:127.0.0.1:${tls_port},cafile=${T}/cert.pem,commonname=not-this-host" \
        >/dev/null 2>"${T}/tls-bad.err"; then
    fail "a TLS client expecting another name was not refused"
fi
grep -q 'does not match hostname "not-this-host"' "${T}/tls-bad.err" \
    || fail "the mismatched-name client failed for another reason: $(cat "${T}/tls-bad.err")"
ok "${proto} echo on 127.0.0.1:${tls_port} with a verified certificate; a mismatched name is refused"

out="$(printf 'exec ok\n' | timeout 30 env -u LD_LIBRARY_PATH "${M}/bin/socat" - 'EXEC:tr a-z A-Z')" \
    || fail "socat - EXEC:tr failed"
[[ "${out}" == "EXEC OK" ]] || fail "EXEC:tr returned '${out}'"
ok "EXEC passes data through a program"

out="$(run procan 2>&1)" || fail "procan: ${out}"
grep -q 'process id' <<<"${out}" || fail "procan printed no process id"
out="$(run filan -s 2>&1)" || fail "filan -s: ${out}"
[[ -n "${out}" ]] || fail "filan -s printed nothing"
for s in socat-chain.sh socat-mux.sh socat-broker.sh; do
    bash -n "${M}/bin/${s}" || fail "bin/${s} does not parse"
done
ok "procan and filan run; the helper scripts parse"

echo "-- socat test passed --"
