#!/usr/bin/env bash
# Runs as root on a new AlmaLinux/Rocky 10 VM: installs the first FreeIPA server.
#
# freeipa-vm sends this over SSH with the settings below exported, after putting
# ADMIN_PASSWORD and DM_PASSWORD in /run/freeipa-vm/secrets.env (tmpfs).  It can
# also be run by hand on any EL10 machine with the same variables.  Safe to
# re-run: an installed server is left as it is.
#
#   FQDN DOMAIN REALM IP     the server's name, the IPA domain and realm, its address
#   SETUP_DNS yes|no         integrated DNS (BIND) for DOMAIN
#   FORWARDERS               DNS forwarders (space-separated; empty: those in resolv.conf)
#   REVERSE_ZONE             e.g. 30.20.10.in-addr.arpa. (empty: --auto-reverse)
#   DNSSEC yes|no            DNSSEC validation of forwarded answers
#   SETUP_CA yes|no          integrated CA (Dogtag); no: CA-less, certificates from
#                            /run/freeipa-vm/certs/{http.p12,dirsrv.p12,ca.crt} with
#                            HTTP_PIN and DIRSRV_PIN in the secrets file
#   ADMIN_EMAIL              recorded on the admin user (optional)
#   QUIET_MAC                the egress NIC's MAC (a --parent deployment): put in the drop zone
set -euo pipefail
: "${FQDN:?}" "${DOMAIN:?}" "${REALM:?}" "${IP:?}" "${SETUP_DNS:?}" "${SETUP_CA:?}"
FORWARDERS=${FORWARDERS:-} DNSSEC=${DNSSEC:-yes} ADMIN_EMAIL=${ADMIN_EMAIL:-} REVERSE_ZONE=${REVERSE_ZONE:-}
log() { printf '[server-install %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

S=/run/freeipa-vm/secrets.env
if [ -f "$S" ]; then
    # shellcheck source=/dev/null
    . "$S"
    rm -f "$S"
fi
trap 'rm -rf /run/freeipa-vm/certs' EXIT

: "${ADMIN_PASSWORD:?no admin password in $S}" "${DM_PASSWORD:?no Directory Manager password in $S}"
installed=no
if [ -f /etc/ipa/default.conf ] && ipactl status >/dev/null 2>&1; then
    log "FreeIPA is already installed and running here; checking its settings only"
    installed=yes
fi

if [ "$installed" = no ]; then
    cloud-init status --wait >/dev/null 2>&1 || true
    hostnamectl set-hostname "$FQDN"
    grep -q "^${IP}[[:space:]]\+$FQDN" /etc/hosts || printf '%s %s %s\n' "$IP" "$FQDN" "${FQDN%%.*}" >>/etc/hosts
    # shellcheck source=/dev/null
    . /etc/os-release
    log "$PRETTY_NAME, $(uname -r)"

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
    log "firewalld: $(firewall-cmd --list-services)"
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

    args=(--unattended --realm "$REALM" --domain "$DOMAIN" --hostname "$FQDN" --ip-address "$IP"
          --admin-password "$ADMIN_PASSWORD" --ds-password "$DM_PASSWORD" --mkhomedir)
    if [ "$SETUP_DNS" = yes ]; then
        args+=(--setup-dns --allow-zone-overlap)
        # The forwarder may answer for 10.in-addr.arpa itself, and then --auto-reverse
        # creates nothing: name the reverse zone when the subnet is known.
        if [ -n "$REVERSE_ZONE" ]; then args+=(--reverse-zone "$REVERSE_ZONE"); else args+=(--auto-reverse); fi
        if [ -n "$FORWARDERS" ]; then
            for f in $FORWARDERS; do args+=(--forwarder "$f"); done
        else
            args+=(--auto-forwarders)
        fi
        [ "$DNSSEC" = yes ] || args+=(--no-dnssec-validation)
    fi
    if [ "$SETUP_CA" != yes ]; then
        c=/run/freeipa-vm/certs
        args+=(--http-cert-file "$c/http.p12" --http-pin "${HTTP_PIN:?}" --dirsrv-cert-file "$c/dirsrv.p12"
               --dirsrv-pin "${DIRSRV_PIN:?}" --ca-cert-file "$c/ca.crt" --no-pkinit)
    fi
    # The passwords are on ipa-server-install's command line for the length of the
    # install (root only on a fresh VM; the installer masks them in its log).
    log "running ipa-server-install (log: /var/log/ipaserver-install.log)"
    ipa-server-install "${args[@]}" >/var/log/freeipa-vm-server-install.out 2>&1 \
        || { tail -n 40 /var/log/freeipa-vm-server-install.out; exit 1; }
    tail -n 25 /var/log/freeipa-vm-server-install.out

fi

export KRB5CCNAME=FILE:/run/freeipa-vm-install.ccache
printf '%s' "$ADMIN_PASSWORD" | kinit admin >/dev/null
unset ADMIN_PASSWORD DM_PASSWORD
# admin has no inetOrgPerson object class, so `mail` needs it added first.
if [ -n "$ADMIN_EMAIL" ] && ! ipa user-show admin | grep -q "Email address: $ADMIN_EMAIL"; then
    ipa user-mod admin --addattr=objectclass=inetorgperson --email="$ADMIN_EMAIL" >/dev/null 2>&1 \
        || ipa user-mod admin --email="$ADMIN_EMAIL" >/dev/null
fi
ipa config-show | grep -q 'Default shell: /bin/bash' || ipa config-mod --defaultshell=/bin/bash >/dev/null
kdestroy >/dev/null 2>&1 || true
log "ipactl status:"
ipactl status
# The default 10 s per check is too short for Dogtag's checks on a busy host.
hc=/etc/ipahealthcheck/ipahealthcheck.conf
if ! grep -q '^timeout' "$hc" 2>/dev/null; then
    sed -i.orig '/^\[default\]/a timeout = 60' "$hc" && rm -f "$hc.orig"
fi
log "ipa-healthcheck (failures only):"
ipa-healthcheck --failures-only --output-type human || true
log "done: https://$FQDN/ipa/ui/"
