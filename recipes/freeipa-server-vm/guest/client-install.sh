#!/usr/bin/env bash
# ipa-client-enroll: enrol this machine (Ubuntu, Debian, or a RHEL-family OS) in
# a FreeIPA domain.  Runs as root.  freeipa-vm sends it over SSH; it also works
# by hand on any machine, given a one-time password from an IPA admin:
#
#   admin$ ipa host-add web1.ipa.example.com --random      # prints the OTP
#   root@web1# OTP=... FQDN=web1.ipa.example.com DOMAIN=ipa.example.com \
#              REALM=IPA.EXAMPLE.COM bash client-install.sh
#
#   FQDN DOMAIN REALM   this machine's name, the domain, the realm
#   SERVERS             IPA servers to use (space-separated); empty: DNS SRV discovery
#   HOSTS_LINES         lines for /etc/hosts ("ip fqdn short", separated by ";"), optional
#   OTP                 the host's one-time password (or in /run/freeipa-vm/secrets.env)
#
# What enrolment configures: SSSD (users, groups, HBAC, sudo rules, SSH keys from
# IPA), sshd's AuthorizedKeysCommand (sss_ssh_authorizedkeys), Kerberos, the host
# keytab, /etc/ipa/ca.crt, and home directories created at first login.
set -euo pipefail
: "${FQDN:?}" "${DOMAIN:?}" "${REALM:?}"
SERVERS=${SERVERS:-} HOSTS_LINES=${HOSTS_LINES:-}
log() { printf '[client-install %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

S=/run/freeipa-vm/secrets.env
if [ -f "$S" ]; then
    # shellcheck source=/dev/null
    . "$S"
    rm -f "$S"
fi
if [ -f /etc/ipa/default.conf ]; then
    log "already enrolled in $(awk -F' = ' '/^realm/{print $2}' /etc/ipa/default.conf); nothing to do"
    exit 0
fi
: "${OTP:?no one-time password (OTP)}"

command -v cloud-init >/dev/null && { cloud-init status --wait >/dev/null 2>&1 || true; }
hostnamectl set-hostname "$FQDN"
if [ -n "$HOSTS_LINES" ]; then
    IFS=';' read -r -a lines <<<"$HOSTS_LINES"
    for l in "${lines[@]}"; do
        # shellcheck disable=SC2086  # "ip fqdn short"
        set -- $l
        grep -q "^$1[[:space:]]\+$2\([[:space:]]\|$\)" /etc/hosts || printf '%s\n' "$l" >>/etc/hosts
    done
fi

# shellcheck source=/dev/null
. /etc/os-release
log "$PRETTY_NAME"
case " $ID ${ID_LIKE:-} " in
    *" debian "*|*" ubuntu "*)
        export DEBIAN_FRONTEND=noninteractive
        apt-get -qq update
        # sssd-tools: sss_cache and friends, for expiring cached users and groups
        apt-get -qq -y install freeipa-client sssd-tools >/dev/null
        log "$(dpkg-query -W -f='freeipa-client ${Version}' freeipa-client)" ;;
    *" rhel "*|*" fedora "*|*" centos "*)
        dnf -y -q install ipa-client
        log "$(rpm -q ipa-client)" ;;
    *) log "unsupported OS: $ID"; exit 1 ;;
esac

args=(--unattended --password "$OTP" --hostname "$FQDN" --domain "$DOMAIN" --realm "$REALM" --mkhomedir)
for s in $SERVERS; do args+=(--server "$s"); done
log "running ipa-client-install (log: /var/log/ipaclient-install.log)"
ipa-client-install "${args[@]}" >/var/log/freeipa-vm-client-install.out 2>&1 \
    || { tail -n 30 /var/log/freeipa-vm-client-install.out; exit 1; }
unset OTP
tail -n 8 /var/log/freeipa-vm-client-install.out
systemctl is-active sssd
grep -rh -i '^AuthorizedKeysCommand ' /etc/ssh/sshd_config /etc/ssh/sshd_config.d 2>/dev/null | sed -n 1p
log "enrolled as $FQDN"
