#!/usr/bin/env bash
# Runs as root on a fresh EL10 VM that has the same FQDN as the server a backup
# came from: installs the same FreeIPA packages and runs ipa-restore.
# freeipa-vm's restore drill streams the backup into /var/lib/ipa/backup/$BACKUP
# first and puts DM_PASSWORD (the Directory Manager password at backup time) in
# /run/freeipa-vm/secrets.env.
#   FQDN IP BACKUP SETUP_DNS
# ipa-restore needs the same FreeIPA version as the backup; the drill compares them.
set -euo pipefail
: "${FQDN:?}" "${IP:?}" "${BACKUP:?}" "${SETUP_DNS:?}"
log() { printf '[restore %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
S=/run/freeipa-vm/secrets.env
# shellcheck source=/dev/null
. "$S"
rm -f "$S"
: "${DM_PASSWORD:?}"

hostnamectl set-hostname "$FQDN"
grep -q "^${IP}[[:space:]]\+$FQDN" /etc/hosts || printf '%s %s %s\n' "$IP" "$FQDN" "${FQDN%%.*}" >>/etc/hosts
pkgs=(ipa-server firewalld)
[ "$SETUP_DNS" = yes ] && pkgs+=(ipa-server-dns)
dnf -y -q install "${pkgs[@]}"
log "$(rpm -q ipa-server)"
d=/var/lib/ipa/backup/$BACKUP
[ -f "$d/header" ] || { log "no backup in $d"; exit 1; }
log "backup header:"
sed -n '1,12p' "$d/header"
log "running ipa-restore (log: /var/log/iparestore.log)"
ipa-restore --unattended --password "$DM_PASSWORD" "$d" >/var/log/freeipa-vm-restore.out 2>&1 \
    || { tail -n 30 /var/log/freeipa-vm-restore.out; exit 1; }
unset DM_PASSWORD
tail -n 5 /var/log/freeipa-vm-restore.out
ipactl status
