#!/usr/bin/env bash
# recipes/openssh/test.sh — check the installed programs from a copy of the prefix
# moved somewhere else: no installed file names the install directory; ssh and sshd
# read their configuration from /etc/ssh, never the prefix's etc/ssh or a /tmp path;
# sshd -t passes on a test config with a generated host key; and sshd finds
# sshd-session and sshd-auth, and scp the ssh it runs, beside themselves (Linux) or
# at the configured system paths (elsewhere).
#
# Nothing listens and nothing connects: sshd runs only with -t and -G, and the ssh
# that scp starts gets ProxyCommand=false.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
PLATFORM="${CVC_PLATFORM:-$(uname -s | tr '[:upper:]' '[:lower:]')}"
echo "-- openssh test (${PLATFORM}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }
skip() { echo "  SKIP: $*"; }

PROGRAMS=(bin/ssh bin/scp bin/sftp bin/ssh-add bin/ssh-agent bin/ssh-keygen bin/ssh-keyscan
          sbin/sshd libexec/sshd-session libexec/sshd-auth libexec/sftp-server
          libexec/ssh-keysign libexec/ssh-pkcs11-helper)
for b in "${PROGRAMS[@]}"; do
    test -x "${P}/${b}" || fail "${b} missing"
done
for f in ssh_config.sample sshd_config.sample moduli; do
    test -s "${P}/etc/ssh/${f}" || fail "etc/ssh/${f} missing"
done
ok "the programs, the sample configs and moduli are present"

# The install directory the package was built into is not named anywhere in it
# (build.sh checks the build's own directories too).
for b in "${PROGRAMS[@]}"; do
    if grep -q -a -F -e "${P}" -e /tmp/cvcpkg-builder "${P}/${b}"; then
        fail "${b} names ${P} or /tmp/cvcpkg-builder"
    fi
done
ok "no program names the install directory or /tmp/cvcpkg-builder"

# Run everything from a copy of the prefix at another path.  Every check reads its
# text from a here-string: with pipefail, `echo "$big" | grep -q` fails when grep
# stops early.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
if [[ -d "${CVC_DEPS_PREFIX:-}/lib" ]]; then
    # openssl and zlib, as a consumer's prefix would hold them.
    mkdir -p "${T}/moved/lib"
    cp -Pp "${CVC_DEPS_PREFIX}"/lib/libcrypto.* "${CVC_DEPS_PREFIX}"/lib/libssl.* \
        "${CVC_DEPS_PREFIX}"/lib/libz.* "${T}/moved/lib/" 2>/dev/null || true
fi
M="${T}/moved"
if [[ "${PLATFORM}" == openbsd ]]; then
    # OpenBSD's ld.so does not expand $ORIGIN (cvcpkg relocates OpenBSD bundles
    # at install time instead), so the moved copy's lib/ is named here.
    run() { ( unset DYLD_LIBRARY_PATH; export LD_LIBRARY_PATH="${M}/lib"; exec "${M}/$1" "${@:2}" ); }
else
    run() { ( unset LD_LIBRARY_PATH DYLD_LIBRARY_PATH; exec "${M}/$1" "${@:2}" ); }
fi
# The paths the programs run each other by: the moved prefix's on Linux
# (relocatable-helper-paths.patch), configure's system paths elsewhere.
if [[ "${PLATFORM}" == linux ]]; then
    HELPERS="${M}"; SSH_BIN="${M}/bin"
else
    HELPERS=/usr; SSH_BIN=/usr/bin
fi

v="$(run bin/ssh -V 2>&1)" || fail "ssh -V: ${v}"
echo "    ${v}"
grep -q '^OpenSSH_10\.4p1' <<<"${v}" || fail "ssh -V does not report OpenSSH_10.4p1"
v="$(run sbin/sshd -V 2>&1)" || fail "sshd -V: ${v}"
grep -q '^OpenSSH_10\.4p1' <<<"${v}" || fail "sshd -V does not report OpenSSH_10.4p1"
ok "ssh and sshd are OpenSSH_10.4p1 and start from the moved prefix"

# Planted configs: the moved prefix's etc/ssh must never be read.
printf 'Host cvcpkg-test.invalid\n    Hostname cvcpkg-planted-prefix.invalid\n' > "${M}/etc/ssh/ssh_config"
printf 'Banner /cvcpkg-planted-prefix\n' > "${M}/etc/ssh/sshd_config"

# --- ssh reads /etc/ssh/ssh_config ---
# Its compiled-in system files are /etc/ssh's (-F /dev/null: no config read at all).
g="$(run bin/ssh -F /dev/null -G cvcpkg-test.invalid 2>/dev/null </dev/null)" || fail "ssh -F /dev/null -G failed"
grep -q -x 'globalknownhostsfile /etc/ssh/ssh_known_hosts /etc/ssh/ssh_known_hosts2' <<<"${g}" \
    || fail "ssh's global known_hosts are not /etc/ssh's: $(grep '^globalknownhostsfile' <<<"${g}")"
# The config files it reads: /etc/ssh/ssh_config when there is one, never the prefix's.
g="$(run bin/ssh -v -G cvcpkg-test.invalid 2>&1 </dev/null)" || fail "ssh -G failed: ${g}"
g="${g//$'\r'/}"                                           # ssh logs lines ending \r\n
grep -q -x 'hostname cvcpkg-planted-prefix.invalid' <<<"${g}" && fail "ssh read ${M}/etc/ssh/ssh_config"
while read -r f; do
    case "${f}" in
        /etc/ssh/*) ;;
        "${M}"/*|"${P}"/*|/tmp/cvcpkg-builder/*|*/etc/ssh/ssh_config)
            fail "ssh read configuration data ${f}" ;;
    esac
done < <(sed -n 's/^debug1: Reading configuration data //p' <<<"${g}")
if [[ -r /etc/ssh/ssh_config ]]; then
    grep -q -x 'debug1: Reading configuration data /etc/ssh/ssh_config' <<<"${g}" \
        || fail "ssh did not read /etc/ssh/ssh_config"
    ok "ssh reads /etc/ssh/ssh_config (and not the prefix's etc/ssh/ssh_config)"
else
    ok "ssh's system files are /etc/ssh's; it reads no prefix or /tmp config (no /etc/ssh/ssh_config here)"
fi
# Definitive where a user and mount namespace can be had (Linux): a planted
# /etc/ssh/ssh_config and sshd_config are what ssh -G and sshd -G (no -f) read.
NS=0
if [[ "${PLATFORM}" == linux ]] && command -v unshare >/dev/null 2>&1 && [[ -d /etc/ssh ]] \
   && unshare -rm sh -c "mount --bind '${T}' /etc/ssh" >/dev/null 2>&1; then
    NS=1
fi
if (( NS )); then
    mkdir -p "${T}/etc-ssh"
    printf 'Host cvcpkg-test.invalid\n    Hostname cvcpkg-planted-system.invalid\n' > "${T}/etc-ssh/ssh_config"
    printf 'Banner /cvcpkg-planted-system\nHostKey %s\n' "${T}/none" > "${T}/etc-ssh/sshd_config"
    # shellcheck disable=SC2016  # $1 and $2 are the inner sh's arguments
    g="$(unshare -rm sh -c 'mount --bind "$1" /etc/ssh && unset LD_LIBRARY_PATH && exec "$2" -G cvcpkg-test.invalid' \
         sh "${T}/etc-ssh" "${M}/bin/ssh" 2>/dev/null </dev/null)" || fail "ssh -G under a planted /etc/ssh failed"
    grep -q -x 'hostname cvcpkg-planted-system.invalid' <<<"${g}" \
        || fail "ssh -G did not read the planted /etc/ssh/ssh_config"
    # shellcheck disable=SC2016
    g="$(unshare -rm sh -c 'mount --bind "$1" /etc/ssh && unset LD_LIBRARY_PATH && exec "$2" -G' \
         sh "${T}/etc-ssh" "${M}/sbin/sshd" 2>&1 </dev/null)" || fail "sshd -G under a planted /etc/ssh failed: ${g}"
    grep -q -i -x 'banner /cvcpkg-planted-system' <<<"${g}" \
        || fail "sshd -G without -f did not read the planted /etc/ssh/sshd_config"
    ok "with /etc/ssh replaced in a mount namespace, ssh -G and sshd -G (no -f) read its ssh_config and sshd_config"
else
    skip "no user and mount namespace: the planted /etc/ssh check"
fi

# --- sshd, from the moved prefix ---
# Its compiled-in system files are /etc/ssh's (-f /dev/null: the defaults).
g="$(run sbin/sshd -G -f /dev/null 2>&1)" || fail "sshd -G -f /dev/null: ${g}"
grep -q -i -x 'modulifile /etc/ssh/moduli' <<<"${g}" || fail "sshd's moduli is not /etc/ssh/moduli"
hk="$(grep -i '^hostkey ' <<<"${g}" || true)"
[[ -n "${hk}" ]] || fail "sshd -G lists no default host keys"
while read -r _ f; do
    case "${f}" in
        /etc/ssh/ssh_host_*_key) ;;
        *) fail "sshd's default host key is ${f}" ;;
    esac
done <<<"${hk}"
ok "sshd's default host keys and moduli are in /etc/ssh"

run bin/ssh-keygen -q -t ed25519 -N '' -C cvcpkg-test -f "${T}/ssh_host_ed25519_key" >/dev/null \
    || fail "ssh-keygen could not generate a host key"
cat > "${T}/sshd_config" <<EOF
HostKey ${T}/ssh_host_ed25519_key
PidFile none
ListenAddress 127.0.0.1
Port 2222
PasswordAuthentication no
KbdInteractiveAuthentication no
Subsystem sftp ${M}/libexec/sftp-server
EOF
# As root, sshd -t also needs the privsep user (sshd) and a root-owned /var/empty.
privsep_ok=1
if [[ "$(id -u)" -eq 0 ]]; then
    if ! id sshd >/dev/null 2>&1 || [[ ! -d /var/empty ]]; then
        privsep_ok=0
    fi
fi
if (( privsep_ok )); then
    out="$(run sbin/sshd -t -f "${T}/sshd_config" 2>&1)" || fail "sshd -t -f <test config>: ${out}"
    ok "sshd -t passes on a test config with a generated ed25519 host key"
else
    skip "sshd -t as root without the sshd user or /var/empty"
fi

g="$(run sbin/sshd -G -f "${T}/sshd_config" 2>&1)" || fail "sshd -G -f <test config>: ${g}"
s="$(sed -n 's/^[Ss]shd[Ss]ession[Pp]ath //p' <<<"${g}")"
a="$(sed -n 's/^[Ss]shd[Aa]uth[Pp]ath //p' <<<"${g}")"
[[ "${s}" == "${HELPERS}/libexec/sshd-session" ]] \
    || fail "sshd runs sshd-session from '${s}', not ${HELPERS}/libexec/sshd-session"
[[ "${a}" == "${HELPERS}/libexec/sshd-auth" ]] \
    || fail "sshd runs sshd-auth from '${a}', not ${HELPERS}/libexec/sshd-auth"
ok "sshd's SshdSessionPath and SshdAuthPath are ${HELPERS}/libexec/sshd-session and sshd-auth"

# --- scp runs the ssh beside it ---
# -F /dev/null and ProxyCommand=false: the ssh it starts reads no config and opens no
# connection; scp only has to name the ssh it executes.
out="$(run bin/scp -v -F /dev/null -o ProxyCommand=false -o BatchMode=yes \
       "${T}/sshd_config" cvcpkg-test.invalid:x 2>&1 </dev/null)" && fail "scp to a ProxyCommand=false host succeeded"
out="${out//$'\r'/}"
grep -q -F "Executing: program ${SSH_BIN}/ssh host cvcpkg-test.invalid" <<<"${out}" \
    || fail "scp does not run ${SSH_BIN}/ssh: $(grep -m1 'Executing:' <<<"${out}" || echo "${out}" | head -3)"
ok "scp runs ${SSH_BIN}/ssh"

if [[ "${PLATFORM}" == linux ]] && command -v readelf >/dev/null 2>&1; then
    for b in "${PROGRAMS[@]}"; do
        rp="$(readelf -d "${M}/${b}" | sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p')"
        case ":${rp}:" in
            *:/*) fail "${b} has an absolute RPATH entry: ${rp}" ;;
        esac
    done
    ok "no program has an absolute RPATH entry"
fi
