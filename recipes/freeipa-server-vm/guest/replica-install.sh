#!/usr/bin/env bash
# Runs as root on a new AlmaLinux/Rocky 10 VM: joins it to an existing FreeIPA
# domain as a replica (ipa-replica-install, client enrolment and promotion in one).
#
# It joins with a one-time password (OTP in /run/freeipa-vm/secrets.env): the
# primary has already run `ipa host-add <fqdn> --random` and put the host in the
# ipaservers host group, so the admin password never reaches the replica.
#
#   FQDN IP DOMAIN REALM       the replica's name and address, the domain and realm
#   PRIMARY PRIMARY_IP         a server to join through
#   SETUP_CA yes|no            also a CA replica (yes for HA of the CA)
#   SETUP_DNS yes|no           also a DNS server; FORWARDERS and DNSSEC as for the server
#   QUIET_MAC                  the egress NIC's MAC (a --parent deployment): put in the drop zone
set -euo pipefail
: "${FQDN:?}" "${IP:?}" "${DOMAIN:?}" "${REALM:?}" "${PRIMARY:?}" "${PRIMARY_IP:?}" "${SETUP_CA:?}" "${SETUP_DNS:?}"
FORWARDERS=${FORWARDERS:-} DNSSEC=${DNSSEC:-yes}
log() { printf '[replica-install %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

S=/run/freeipa-vm/secrets.env
if [ -f "$S" ]; then
    # shellcheck source=/dev/null
    . "$S"
    rm -f "$S"
fi
if [ -f /etc/ipa/default.conf ] && ipactl status >/dev/null 2>&1; then
    log "this machine is already an IPA server; nothing to do"
    exit 0
fi
: "${OTP:?no one-time password in $S}"

cloud-init status --wait >/dev/null 2>&1 || true
hostnamectl set-hostname "$FQDN"
grep -q "^${IP}[[:space:]]\+$FQDN" /etc/hosts || printf '%s %s %s\n' "$IP" "$FQDN" "${FQDN%%.*}" >>/etc/hosts
grep -q "[[:space:]]$PRIMARY\([[:space:]]\|$\)" /etc/hosts || printf '%s %s %s\n' "$PRIMARY_IP" "$PRIMARY" "${PRIMARY%%.*}" >>/etc/hosts

pkgs=(ipa-server ipa-healthcheck firewalld chrony)
[ "$SETUP_DNS" = yes ] && pkgs+=(ipa-server-dns)
log "installing ${pkgs[*]}"
dnf -y -q install "${pkgs[@]}"
log "$(rpm -q ipa-server)"
systemctl enable --now firewalld >/dev/null 2>&1
fw=(--add-service=freeipa-4 --add-service=ssh)
[ "$SETUP_DNS" = yes ] && fw+=(--add-service=dns)
firewall-cmd -q --permanent "${fw[@]}"
# Nothing else listens here; drop the default zone's cockpit opening.
firewall-cmd -q --permanent --remove-service=cockpit 2>/dev/null || true
firewall-cmd -q --reload
# QUIET_MAC: the egress NIC of a VM on a --parent bridge.  Nothing may reach the
# server through it: packages, time and updates go out, and only their replies
# come back (the drop zone admits nothing new).
if [ -n "${QUIET_MAC:-}" ]; then
    qif=$(ip -o link | awk -v m="${QUIET_MAC,,}" 'tolower($0) ~ m { sub(/:$/, "", $2); print $2; exit }')
    [ -n "$qif" ] || { log "no interface with MAC $QUIET_MAC"; exit 1; }
    qcon=$(nmcli -g GENERAL.CONNECTION device show "$qif" 2>/dev/null || true)
    # NetworkManager keeps the zone across reboots; firewall-cmd applies it now.
    [ -z "$qcon" ] || nmcli connection modify "$qcon" connection.zone drop
    firewall-cmd -q --zone=drop --change-interface="$qif"
    log "firewalld: $qif ($QUIET_MAC) in the drop zone"
fi

args=(--unattended --password "$OTP" --hostname "$FQDN" --ip-address "$IP"
      --domain "$DOMAIN" --realm "$REALM" --server "$PRIMARY" --mkhomedir)
[ "$SETUP_CA" = yes ] && args+=(--setup-ca)
if [ "$SETUP_DNS" = yes ]; then
    args+=(--setup-dns --allow-zone-overlap)
    if [ -n "$FORWARDERS" ]; then
        for f in $FORWARDERS; do args+=(--forwarder "$f"); done
    else
        args+=(--auto-forwarders)
    fi
    [ "$DNSSEC" = yes ] || args+=(--no-dnssec-validation)
fi
log "running ipa-replica-install through $PRIMARY (log: /var/log/ipareplica-install.log)"
ipa-replica-install "${args[@]}" >/var/log/freeipa-vm-replica-install.out 2>&1 \
    || { tail -n 40 /var/log/freeipa-vm-replica-install.out; exit 1; }
unset OTP
tail -n 15 /var/log/freeipa-vm-replica-install.out
log "ipactl status:"
ipactl status
# The default 10 s per check is too short for Dogtag's checks on a busy host.
hc=/etc/ipahealthcheck/ipahealthcheck.conf
if ! grep -q '^timeout' "$hc" 2>/dev/null; then
    sed -i.orig '/^\[default\]/a timeout = 60' "$hc" && rm -f "$hc.orig"
fi
log "ipa-healthcheck (failures only):"
ipa-healthcheck --failures-only --output-type human || true
