# shellcheck shell=bash disable=SC2153  # settings come from deployment.env
# freeipa-vm: the commands.  See `freeipa-vm help` and docs/freeipa.md.

usage() {
    cat <<'EOF'
freeipa-vm: instantiate a FreeIPA backend (servers, replicas, enrolled clients)
on an Incus or LXD host, local or reached over SSH.

  freeipa-vm init DEPLOYMENT --domain DOMAIN [options]    record settings; touches nothing
  freeipa-vm set DEPLOYMENT KEY=VALUE...   change a recorded setting (then `up` applies it)
  freeipa-vm up DEPLOYMENT                 project, bridge, image, the primary server
  freeipa-vm replica DEPLOYMENT NAME [--ip IP] [--target MEMBER] [--mac MAC] [--egress-mac MAC]
                                           add a replica (HA), on another cluster member if given
  freeipa-vm client DEPLOYMENT NAME [--ip IP] [--image IMG] [--target MEMBER] [--mac MAC] [--egress-mac MAC]
                                           a test client VM, enrolled
  freeipa-vm enroll DEPLOYMENT [USER@]HOST --fqdn FQDN [--ip IP]   enrol an existing machine
  freeipa-vm admin DEPLOYMENT [--on NAME] [-- CMD...]     run ipa commands (stdin script) as admin
  freeipa-vm ssh DEPLOYMENT NAME [CMD...]                 root shell on a VM
  freeipa-vm bind-account DEPLOYMENT NAME                 a read-only LDAP system account
  freeipa-vm ldap-check DEPLOYMENT --bind NAME [--from TARGET] [--user UID]
                                           LDAPS bind + memberOf search, as an application would
  freeipa-vm nat DEPLOYMENT open|close     NAT on the bridge by hand (e.g. for dnf upgrade)
  freeipa-vm connection DEPLOYMENT [--out DIR] [--bind NAME] [--with-admin]
                                           CA certificate + URIs for a consumer, 0600
  freeipa-vm verify DEPLOYMENT             services, healthcheck, web UI, JSON-RPC API
  freeipa-vm backup DEPLOYMENT [--on NAME] full ipa-backup, pulled here and encrypted
  freeipa-vm schedule-backups DEPLOYMENT [--on NAME] [--calendar SPEC] [--keep N]
  freeipa-vm pull-backups DEPLOYMENT [--on NAME]          copy new server backups here
  freeipa-vm restore-drill DEPLOYMENT [--backup FILE] [--keep]
                                           rebuild a server from code + a backup, isolated
  freeipa-vm status DEPLOYMENT             settings, VMs, backups
  freeipa-vm plan DEPLOYMENT               what `down` would delete (read-only)
  freeipa-vm policy check DIR              check a policy directory (YAML); touches nothing
  freeipa-vm policy plan DEPLOYMENT DIR [--on NAME] [--protect PREFIX]
                                           what `policy apply` would change (ansible --check --diff)
  freeipa-vm policy apply DEPLOYMENT DIR [--on NAME] [--protect PREFIX]
                                           bring groups, host groups, HBAC and sudo rules in line
                                           with DIR (ansible-freeipa; txwtf- names are refused)
  freeipa-vm down DEPLOYMENT [--yes] [--purge]            delete what this deployment made

init options (defaults in brackets):
  --domain DOMAIN          IPA DNS domain, e.g. ipa.example.com (required)
  --realm REALM            Kerberos realm [DOMAIN upper-cased]
  --server NAME            the primary's host name [ipa1]; its FQDN is NAME.DOMAIN
  --host [USER@]HOST       the Incus/LXD host [this machine]
  --cli incus|lxc          [whichever the host has]
  --project NAME           [freeipa-DEPLOYMENT]
  --target MEMBER          cluster member for every VM
  --pool POOL              storage pool [the default project's root pool]
  --subnet A.B.C.0/24      create a bridge with this subnet (servers .10-.19, clients .20-.99)
  --bridge NAME            that bridge's name [fipa-DEPLOYMENT, max 15 chars]
  --network NAME           use this existing managed network instead (give --ip per VM)
  --parent BRIDGE          or a host bridge Incus/LXD doesn't manage (e.g. a VXLAN-joined management
                           network): a bridged NIC with a static address from the seed, no DHCP.
                           Needs --subnet (that bridge's /24; nothing is created), --ip per VM and --egress
  --mtu N                  the --parent NIC's MTU (e.g. 1450 over VXLAN) [the bridge's]
  --egress macvlan:IFACE|network:NAME   with --parent: a second NIC, by DHCP, for packages, time and
                           updates; firewalld puts it in the drop zone, so the servers answer only on --parent
  --mac MAC --egress-mac MAC          the primary's NIC addresses [random 00:16:3e:...], e.g. to
                           reserve them in an external DHCP server before `up`
  --ip IP                  the primary's address on --network or --parent
  --dns yes|no             integrated DNS [yes]
  --forwarder IP           DNS forwarder (repeatable) [the bridge's gateway]
  --dnssec-validation yes|no  [no when forwarding to the bridge's dnsmasq, else yes]
  --ca yes|no              integrated CA [yes]; no: CA-less, with --certs DIR
  --certs DIR              CA-less: http.p12 dirsrv.p12 ca.crt, pins in http.pin dirsrv.pin
  --admin-email EMAIL      recorded on the admin user
  --cpu N --memory SIZE --disk SIZE   server size [2, 4GiB, 20GiB]
  --image ALIAS            server image already on the host [the pinned AlmaLinux 10 GenericCloud]
  --image-arch x86_64_v2|x86_64       pinned image build [x86_64_v2: runs on any x86-64-v2 CPU]
  --client-image IMG       for `client` [images:ubuntu/24.04/cloud on Incus, ubuntu:24.04 on LXD]
  --nat install|on         NAT on the bridge only while packages install [install] or always
  --isolate yes|no         ACL on every VM: ingress from the deployment's /24 (+ --ingress-allow) only,
                           no egress to other private ranges [yes with a created bridge]
  --ingress-allow CIDR[:tcp/636,...]  repeatable: also admit these sources (e.g. an application's
                           /32 on tcp/636)
  --bind-account NAME      repeatable: a read-only LDAP system account `up` creates
  --drill-subnet A.B.C.0/24  isolated bridge for restore drills [the next /24 after --subnet]

Environment: FREEIPA_VM_HOME (state, default ~/.local/share/freeipa-vm),
FREEIPA_VM_SECRET_HOOK (run as `hook store DEPLOYMENT NAME FILE` for each new secret),
FREEIPA_VM_TARGET_SSH_OPTS (extra ssh options for ssh: targets of enroll and ldap-check),
FREEIPA_VM_HOST_CACHE (image and seed cache on the host, default ~/.cache/freeipa-vm),
FREEIPA_VM_ANSIBLE_BIN (the bin/ holding ansible-playbook for `policy`; default: this prefix, then PATH).
EOF
}

main() {
    local cmd=${1:-help}
    shift || true
    case "$cmd" in
        help|-h|--help) usage ;;
        version|--version) printf 'freeipa-vm %s\n' "$FREEIPA_VM_VERSION" ;;
        init|set|up|replica|client|enroll|admin|ssh|bind-account|ldap-check|nat|connection|verify|backup|schedule-backups|pull-backups|restore-drill|status|plan|down)
            [ $# -ge 1 ] || die "usage: freeipa-vm $cmd DEPLOYMENT ..."
            "cmd_${cmd//-/_}" "$@" ;;
        policy) cmd_policy "$@" ;;
        *) usage >&2; die "unknown command: $cmd" ;;
    esac
}

# ── init ──────────────────────────────────────────────────────────────────

cmd_init() {
    set_paths "$1"
    shift
    [ ! -f "$SETTINGS" ] || die "deployment $DEPLOYMENT already exists ($SETTINGS); change it with freeipa-vm down/init, or edit that file"
    local domain="" realm="" server=ipa1 host="" cli="" project="" target="" pool="" subnet="" bridge="" network=""
    local ip="" dns=yes ca=yes certs="" email="" cpu=2 mem=4GiB disk=20GiB image="" arch=x86_64_v2 client_image=""
    local fwd="" dnssec="" allow="" drill="" nat="" isolate="" binds="" parent="" mtu="" egress="" mac="" emac=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --domain) domain=$2 ;; --realm) realm=$2 ;; --server) server=$2 ;; --host) host=$2 ;;
            --cli) cli=$2 ;; --project) project=$2 ;; --target) target=$2 ;; --pool) pool=$2 ;;
            --subnet) subnet=$2 ;; --bridge) bridge=$2 ;; --network) network=$2 ;; --ip) ip=$2 ;;
            --parent) parent=$2 ;; --mtu) mtu=$2 ;; --egress) egress=$2 ;;
            --mac) mac=$2 ;; --egress-mac) emac=$2 ;;
            --dns) dns=$2 ;; --ca) ca=$2 ;; --certs) certs=$2 ;; --admin-email) email=$2 ;;
            --cpu) cpu=$2 ;; --memory) mem=$2 ;; --disk) disk=$2 ;; --image) image=$2 ;;
            --image-arch) arch=$2 ;; --client-image) client_image=$2 ;;
            --forwarder) fwd="${fwd:+$fwd }$2" ;; --dnssec-validation) dnssec=$2 ;;
            --ingress-allow) allow="${allow:+$allow }$2" ;; --drill-subnet) drill=$2 ;;
            --nat) nat=$2 ;; --isolate) isolate=$2 ;; --bind-account) binds="${binds:+$binds }$2" ;;
            *) die "init: unknown option $1" ;;
        esac
        shift 2
    done
    [[ $domain =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || die "--domain: give a DNS domain with at least two labels"
    [ -n "$realm" ] || realm=$(printf '%s' "$domain" | tr '[:lower:]' '[:upper:]')
    # ipa-server-install refuses a one-label realm ("single label realms are not supported").
    [[ $realm =~ ^[A-Z0-9-]+(\.[A-Z0-9-]+)+$ ]] || die "--realm: give an upper-case realm with at least two labels, e.g. ${domain^^} (FreeIPA refuses a single-label realm such as ${realm%%.*})"
    valid_name "$server" || die "--server: bad host name $server"
    [[ $dns =~ ^(yes|no)$ && $ca =~ ^(yes|no)$ ]] || die "--dns and --ca take yes or no"
    [ "$ca" = yes ] || [ -d "$certs" ] || die "--ca no needs --certs DIR (http.p12, dirsrv.p12, ca.crt, http.pin, dirsrv.pin)"
    local nic_mode=bridge
    [ -z "$network" ] || nic_mode=network
    if [ -n "$parent" ]; then
        [ -z "$network" ] || die "give --network (a managed network) or --parent (an unmanaged bridge), not both"
        nic_mode=parent
    fi
    [ -z "$mac" ] || valid_mac "$mac" || die "--mac: give a lower-case MAC such as 00:16:3e:12:34:56"
    [ -z "$emac" ] || valid_mac "$emac" || die "--egress-mac: give a lower-case MAC such as 00:16:3e:12:34:56"
    if [ "$nic_mode" = parent ]; then
        [[ $parent =~ ^[A-Za-z0-9_.-]{1,15}$ ]] || die "--parent: bad interface name $parent"
        valid_subnet24 "$subnet" || die "--parent needs --subnet: the bridge's A.B.C.0/24 (it is not created)"
        in_subnet24 "$ip" "$subnet" || die "--parent needs --ip for the primary, in $subnet"
        [[ $egress =~ ^(macvlan|network):[A-Za-z0-9_.-]{1,63}$ ]] \
            || die "--parent needs --egress macvlan:IFACE or network:NAME: there is no NAT window on a bridge we don't manage"
        [ -z "$mtu" ] || [[ $mtu =~ ^[0-9]{3,5}$ ]] || die "--mtu: give a number such as 1450"
        [ -z "$nat" ] || [ "$nat" = on ] || die "--nat install needs a bridge freeipa-vm creates (not --parent)"
        [ "${isolate:-no}" = no ] && [ -z "$allow" ] || die "--isolate and --ingress-allow need a bridge freeipa-vm creates (not --parent); firewalld on the servers filters instead"
        nat=on isolate=no bridge=$parent
        if [ -z "$drill" ]; then
            local o
            IFS=. read -r _ _ o _ <<<"$subnet"
            [ "$o" -lt 255 ] && drill="${subnet%.*.*}.$((o + 1)).0/24"
        fi
    else
        [ -z "$egress$mtu$emac" ] || die "--egress, --mtu and --egress-mac go with --parent"
    fi
    if [ "$nic_mode" = network ]; then
        [ -z "$subnet" ] || die "give --subnet (create a bridge) or --network (use one), not both"
        valid_ip "$ip" || die "--network needs --ip for the primary"
        bridge=$network
    elif [ "$nic_mode" = bridge ]; then
        valid_subnet24 "$subnet" || die "--subnet: give an unused A.B.C.0/24 (or use --network)"
        [ -n "$bridge" ] || bridge=$(printf '%.15s' "fipa-$DEPLOYMENT")
        [ -n "$ip" ] || ip=$(host_ip "$subnet" 10)
        if [ -z "$drill" ]; then
            local o
            IFS=. read -r _ _ o _ <<<"$subnet"
            [ "$o" -lt 255 ] && drill="${subnet%.*.*}.$((o + 1)).0/24"
        fi
        if [ -z "$fwd" ] && [ "$dns" = yes ]; then
            fwd=$(host_ip "$subnet" 1)
            [ -n "$dnssec" ] || dnssec=no
        fi
    fi
    [ -n "$dnssec" ] || dnssec=yes
    if [ -n "$network" ]; then
        [ -z "$nat" ] || [ "$nat" = on ] || die "--nat install needs a bridge freeipa-vm creates (not --network)"
        nat=on
        [ -n "$isolate" ] || isolate=no
    fi
    [ -n "$nat" ] || nat=install
    [ -n "$isolate" ] || isolate=yes
    [[ $nat =~ ^(install|on)$ && $isolate =~ ^(yes|no)$ ]] || die "--nat takes install or on, --isolate yes or no"
    local b
    for b in $binds; do [[ $b =~ ^[a-z][a-z0-9-]{0,31}$ ]] || die "--bind-account: bad name $b"; done
    [ -n "$project" ] || project="freeipa-$DEPLOYMENT"
    valid_name "$project" || die "--project: bad name $project"
    HOST=$host
    [ -n "$cli" ] || cli=$(detect_cli)
    CLI=$cli
    if [ -z "$pool" ]; then
        pool=$(cli profile device get default root pool --project default 2>/dev/null || true)
        [ -n "$pool" ] || die "no default storage pool found; give --pool"
    fi
    if [ -z "$client_image" ]; then
        if [ "$cli" = incus ]; then client_image=images:ubuntu/24.04/cloud; else client_image=ubuntu:24.04; fi
    fi
    ensure_dirs
    local owner=${FREEIPA_VM_OWNER:-"freeipa-vm:$DEPLOYMENT@$(hostname -s)"}
    : >"$SETTINGS"
    chmod 600 "$SETTINGS"
    save_setting DEPLOYMENT "$DEPLOYMENT"
    save_setting OWNER "$owner"
    save_setting DOMAIN "$domain"
    save_setting REALM "$realm"
    save_setting SERVER "$server"
    save_setting HOST "$host"
    save_setting CLI "$cli"
    save_setting PROJECT "$project"
    save_setting TARGET "$target"
    save_setting POOL "$pool"
    save_setting SUBNET "$subnet"
    save_setting BRIDGE "$bridge"
    save_setting BRIDGE_CREATE "$([ "$nic_mode" = bridge ] && echo yes || echo no)"
    save_setting NIC_MODE "$nic_mode"
    save_setting MTU "$mtu"
    save_setting EGRESS "$egress"
    save_setting SETUP_DNS "$dns"
    save_setting SETUP_CA "$ca"
    save_setting CERTS_DIR "$certs"
    save_setting FORWARDERS "$fwd"
    save_setting DNSSEC "$dnssec"
    save_setting ADMIN_EMAIL "$email"
    save_setting CPU "$cpu"
    save_setting MEMORY "$mem"
    save_setting DISK "$disk"
    save_setting IMAGE "$image"
    save_setting IMAGE_ARCH "$arch"
    save_setting CLIENT_IMAGE "$client_image"
    save_setting INGRESS_ALLOW "$allow"
    save_setting NAT "$nat"
    save_setting ISOLATE "$isolate"
    save_setting BIND_ACCOUNTS "$binds"
    save_setting DRILL_SUBNET "$drill"
    save_setting REPLICAS ""
    save_setting CLIENTS ""
    save_setting "IP_${server//-/_}" "$ip"
    [ -z "$mac" ] || save_setting "MAC_${server//-/_}" "$mac"
    [ -z "$emac" ] || save_setting "EGRESS_MAC_${server//-/_}" "$emac"
    log "deployment $DEPLOYMENT recorded in $SETTINGS"
    log "  $realm / $domain, primary $server.$domain ($ip) on ${host:-this host} via $cli, project $project, bridge $bridge"
    log "next: freeipa-vm up $DEPLOYMENT"
}

# ── set ───────────────────────────────────────────────────────────────────

# Settings that can change after `up`; the rest (domain, realm, names, subnet,
# host) are fixed for a deployment's life.
SETTABLE="INGRESS_ALLOW ISOLATE NAT BIND_ACCOUNTS ADMIN_EMAIL CPU MEMORY DISK CLIENT_IMAGE IMAGE IMAGE_ARCH FORWARDERS DRILL_SUBNET"

cmd_set() {
    load_deployment "$1"
    shift
    [ $# -gt 0 ] || die "usage: freeipa-vm set DEPLOYMENT KEY=VALUE... (keys: $SETTABLE)"
    local kv k
    for kv in "$@"; do
        k=${kv%%=*}
        [[ " $SETTABLE " == *" $k "* ]] || die "$k cannot be changed with set (keys: $SETTABLE)"
        save_setting "$k" "${kv#*=}"
        log "$k=${kv#*=}"
    done
    log "apply with: freeipa-vm up $DEPLOYMENT (new VMs get new sizes; FORWARDERS apply to new servers)"
}

# ── up ────────────────────────────────────────────────────────────────────

preflight() {
    need ssh
    need ssh-keygen
    cli version >/dev/null 2>&1 || die "cannot run $CLI on ${HOST:-this host}"
}

cmd_up() {
    load_deployment "$1"
    preflight
    ensure_dirs
    ensure_ssh_key
    gen_secret admin.password
    gen_secret dm.password
    gen_secret backup.passphrase
    ensure_project
    ensure_bridge
    ensure_acl
    nat_window open
    trap 'nat_window close || true' EXIT
    local img b
    img=$(image_ref)
    create_vm "$SERVER" "$(vm_ip "$SERVER")" alma "$img" "$CPU" "$MEMORY" "$DISK" "$BRIDGE" server
    install_server
    nat_window close
    set_dns_forwarding
    fetch_ca
    for b in ${BIND_ACCOUNTS:-}; do ensure_bind_account "$b"; done
    log "primary $SERVER.$DOMAIN is up: https://$SERVER.$DOMAIN/ipa/ui/ (admin password: $SECRETS/admin.password)"
    log "CA certificate for clients: $WORK/ca.crt"
}

install_server() {
    local -a env=(FQDN="$SERVER.$DOMAIN" DOMAIN="$DOMAIN" REALM="$REALM" IP="$(vm_ip "$SERVER")"
        SETUP_DNS="$SETUP_DNS" SETUP_CA="$SETUP_CA" FORWARDERS="$FORWARDERS" DNSSEC="$DNSSEC"
        ADMIN_EMAIL="$ADMIN_EMAIL" REVERSE_ZONE="$(reverse_zone)" QUIET_MAC="$(setting "EGRESS_MAC_${SERVER//-/_}")")
    {
        printf 'ADMIN_PASSWORD=%q\nDM_PASSWORD=%q\n' "$(secret admin.password)" "$(secret dm.password)"
        if [ "$SETUP_CA" != yes ]; then
            printf 'HTTP_PIN=%q\nDIRSRV_PIN=%q\n' "$(cat "$CERTS_DIR/http.pin")" "$(cat "$CERTS_DIR/dirsrv.pin")"
        fi
    } | send_secrets "$SERVER"
    if [ "$SETUP_CA" != yes ]; then
        tar -C "$CERTS_DIR" -cf - http.p12 dirsrv.p12 ca.crt \
            | guest_ssh "$SERVER" 'umask 077; mkdir -p /run/freeipa-vm/certs && tar -C /run/freeipa-vm/certs -xf -'
    fi
    guest_run "$SERVER" server-install.sh "${env[@]}"
}

# reverse_zone: the in-addr.arpa zone of the bridge's /24, when we made the bridge.
reverse_zone() {
    [ "$BRIDGE_CREATE" = yes ] && valid_subnet24 "$SUBNET" || return 0
    local a b c
    IFS=. read -r a b c _ <<<"$SUBNET"
    printf '%s.%s.%s.in-addr.arpa.' "$c" "$b" "$a"
}

fetch_ca() {
    guest_ssh "$SERVER" cat /etc/ipa/ca.crt >"$WORK/ca.crt"
}

# next_ip FIRST LAST: the first address of SUBNET in .FIRST-.LAST not yet used.
next_ip() {
    local n ip used
    used=" $(set | sed -n 's/^IP_[a-z0-9_]*=\(.*\)$/\1/p' | tr -d "'" | tr '\n' ' ') "
    for n in $(seq "$1" "$2"); do
        ip=$(host_ip "$SUBNET" "$n")
        [[ $used == *" $ip "* ]] || { printf '%s' "$ip"; return; }
    done
    die "no free address in .$1-.$2 of $SUBNET"
}

# vm_args NAME "$@": parse --ip/--image for replica and client.
pick_ip() { # pick_ip NAME GIVEN FIRST LAST
    local cur
    cur=$(vm_ip "$1")
    if [ -n "$cur" ]; then printf '%s' "$cur"; return; fi
    if [ -n "$2" ]; then
        valid_ip "$2" || die "bad --ip $2"
        [ "$(nic_mode)" != parent ] || in_subnet24 "$2" "$SUBNET" || die "--ip $2 is not in $SUBNET"
        printf '%s' "$2"
        return
    fi
    [ "$BRIDGE_CREATE" = yes ] || die "on an existing network give --ip"
    next_ip "$3" "$4"
}

# one_time_password FQDN IP: `ipa host-add --random` on the primary; prints the OTP.
one_time_password() {
    local fqdn=$1 ip=$2
    admin_run <<EOF
set -euo pipefail
if ipa host-show "$fqdn" >/dev/null 2>&1; then
    ipa host-mod "$fqdn" --random --raw | sed -n 's/^ *randompassword: //p'
elif [ "$SETUP_DNS" = yes ] && [ -n "$ip" ]; then
    ipa host-add "$fqdn" --ip-address="$ip" --random --raw | sed -n 's/^ *randompassword: //p'
else
    ipa host-add "$fqdn" --force --random --raw | sed -n 's/^ *randompassword: //p'
fi
EOF
}

add_to_list() { # add_to_list KEY NAME
    local cur=" ${!1-} "
    [[ $cur == *" $2 "* ]] || save_setting "$1" "$(printf '%s %s' "${!1-}" "$2" | xargs)"
}

# record_vm_options NAME TARGET MAC EGRESS_MAC: a VM's cluster member and NIC
# addresses, recorded before it is created (and never changed after).
record_vm_options() {
    local name=$1 target=$2 cur
    if [ -n "$target" ]; then
        [[ $target =~ ^[A-Za-z0-9_.-]{1,63}$ ]] || die "--target: bad member name $target"
        cur=$(setting "TARGET_${name//-/_}")
        [ -z "$cur" ] || [ "$cur" = "$target" ] || die "$name is recorded on member $cur, not $target"
        save_setting "TARGET_${name//-/_}" "$target"
    fi
    record_mac "$name" MAC "$3" --mac
    if [ -n "$4" ]; then
        [ "$(nic_mode)" = parent ] || die "--egress-mac goes with a --parent deployment"
        record_mac "$name" EGRESS_MAC "$4" --egress-mac
    fi
}

# record_mac NAME KEY MAC OPTION: KEY_<name>=MAC, unless a different one is recorded.
record_mac() {
    [ -n "$3" ] || return 0
    valid_mac "$3" || die "$4: give a lower-case MAC such as 00:16:3e:12:34:56"
    local cur
    cur=$(setting "${2}_${1//-/_}")
    [ -z "$cur" ] || [ "$cur" = "$3" ] || die "$1 already has $4 $cur"
    save_setting "${2}_${1//-/_}" "$3"
}

cmd_replica() {
    load_deployment "$1"
    local name=${2:?usage: freeipa-vm replica DEPLOYMENT NAME [--ip IP] [--target MEMBER] [--mac MAC] [--egress-mac MAC]}
    local want_ip="" target="" mac="" emac=""
    shift 2
    while [ $# -gt 0 ]; do
        case "$1" in
            --ip) want_ip=$2 ;; --target) target=$2 ;; --mac) mac=$2 ;; --egress-mac) emac=$2 ;;
            *) die "replica: unknown option $1" ;;
        esac
        shift 2
    done
    valid_name "$name" || die "bad name $name"
    [ "$name" != "$SERVER" ] || die "$name is the primary"
    preflight
    local ip
    ip=$(pick_ip "$name" "$want_ip" 11 19)
    record_vm_options "$name" "$target" "$mac" "$emac"
    save_setting "IP_${name//-/_}" "$ip"
    nat_window open
    trap 'nat_window close || true' EXIT
    create_vm "$name" "$ip" alma "$(image_ref)" "$CPU" "$MEMORY" "$DISK" "$BRIDGE" server
    if guest_ssh "$name" 'test -f /etc/ipa/default.conf && ipactl status >/dev/null 2>&1'; then
        log "$name is already a server"
    else
        log "creating $name.$DOMAIN on the primary and adding it to ipaservers"
        local otp
        otp=$(one_time_password "$name.$DOMAIN" "$ip")
        [ -n "$otp" ] || die "no one-time password for $name"
        admin_run <<EOF >/dev/null
ipa hostgroup-add-member ipaservers --hosts="$name.$DOMAIN" >/dev/null || true
EOF
        printf 'OTP=%q\n' "$otp" | send_secrets "$name"
        guest_run "$name" replica-install.sh FQDN="$name.$DOMAIN" IP="$ip" DOMAIN="$DOMAIN" REALM="$REALM" \
            PRIMARY="$SERVER.$DOMAIN" PRIMARY_IP="$(vm_ip "$SERVER")" SETUP_CA="$SETUP_CA" \
            SETUP_DNS="$SETUP_DNS" FORWARDERS="$FORWARDERS" DNSSEC="$DNSSEC" \
            QUIET_MAC="$(setting "EGRESS_MAC_${name//-/_}")"
    fi
    nat_window close
    add_to_list REPLICAS "$name"
    set_dns_forwarding
    if [ "$SETUP_DNS" = yes ]; then
        # The new server's SRV, URI and ipa-ca records (idempotent).
        admin_run <<<'ipa dns-update-system-records >/dev/null' || warn "ipa dns-update-system-records failed"
    fi
    # A new replica gets a share of the UID/GID (DNA) range only when it first
    # creates an entry; get it now, so it can create users if the primary is lost.
    admin_run "$name" <<'EOF' || warn "could not give $name a DNA range"
if ! ipa-replica-manage dnarange-show 2>/dev/null | grep -q "^$(hostname -f): [0-9]"; then
    ipa user-add freeipa-vm-dna-probe --first=dna --last=probe >/dev/null
    ipa user-del freeipa-vm-dna-probe >/dev/null
fi
ipa-replica-manage dnarange-show 2>/dev/null
EOF
    log "replica $name.$DOMAIN joined. Topology:"
    admin_run <<'EOF'
ipa topologysegment-find domain --sizelimit=0 | grep -E 'Segment name|Left node|Right node' || true
ipa server-find --sizelimit=0 | grep -E 'Server name' || true
EOF
}

# enroll_target TARGET FQDN IP: OTP from the primary, then client-install.sh on TARGET.
enroll_target() {
    local t=$1 fqdn=$2 ip=$3 otp servers="" hosts="" s
    if target_ssh "$t" test -f /etc/ipa/default.conf 2>/dev/null; then
        log "${t#ssh:} is already enrolled"
        return 0
    fi
    otp=$(one_time_password "$fqdn" "$ip")
    [ -n "$otp" ] || die "no one-time password for $fqdn"
    if [ "$SETUP_DNS" != yes ] || [[ $t == ssh:* ]]; then
        for s in $SERVER $REPLICAS; do
            servers+=" $s.$DOMAIN"
            hosts+="$(vm_ip "$s") $s.$DOMAIN $s;"
        done
    fi
    [ -z "$ip" ] || hosts+="$ip $fqdn ${fqdn%%.*};"
    printf 'OTP=%q\n' "$otp" | send_secrets "$t"
    guest_run "$t" client-install.sh FQDN="$fqdn" DOMAIN="$DOMAIN" REALM="$REALM" \
        SERVERS="$(xargs <<<"$servers")" HOSTS_LINES="${hosts%;}"
}

cmd_client() {
    load_deployment "$1"
    local name=${2:?usage: freeipa-vm client DEPLOYMENT NAME [--ip IP] [--image IMG] [--target MEMBER] [--mac MAC] [--egress-mac MAC]}
    local want_ip="" img=$CLIENT_IMAGE target="" mac="" emac=""
    shift 2
    while [ $# -gt 0 ]; do
        case "$1" in
            --ip) want_ip=$2 ;; --image) img=$2 ;;
            --target) target=$2 ;; --mac) mac=$2 ;; --egress-mac) emac=$2 ;;
            *) die "client: unknown option $1" ;;
        esac
        shift 2
    done
    valid_name "$name" || die "bad name $name"
    preflight
    local ip
    ip=$(pick_ip "$name" "$want_ip" 20 99)
    record_vm_options "$name" "$target" "$mac" "$emac"
    save_setting "IP_${name//-/_}" "$ip"
    nat_window open
    trap 'nat_window close || true' EXIT
    create_vm "$name" "$ip" cloudimg "$img" 1 1GiB 10GiB "$BRIDGE" client
    add_to_list CLIENTS "$name"
    enroll_target "$name" "$name.$DOMAIN" "$ip"
    nat_window close
}

cmd_enroll() {
    load_deployment "$1"
    local target=${2:?usage: freeipa-vm enroll DEPLOYMENT [USER@]HOST --fqdn FQDN [--ip IP]} fqdn="" ip=""
    shift 2
    while [ $# -gt 0 ]; do
        case "$1" in --fqdn) fqdn=$2 ;; --ip) ip=$2 ;; *) die "enroll: unknown option $1" ;; esac
        shift 2
    done
    [[ $fqdn == *".$DOMAIN" ]] || die "--fqdn must be a name in $DOMAIN"
    enroll_target "ssh:$target" "$fqdn" "$ip"
}

# ── admin, ssh ────────────────────────────────────────────────────────────

cmd_admin() {
    load_deployment "$1"
    shift
    local on=$SERVER
    if [ "${1:-}" = --on ]; then on=$2; shift 2; fi
    if [ "${1:-}" = -- ]; then
        shift
        printf '%q ' "$@" | admin_run "$on"
    else
        admin_run "$on"
    fi
}

cmd_ssh() {
    load_deployment "$1"
    local name=${2:-$SERVER}
    shift 2 || shift
    local -a o=()
    local l
    while IFS= read -r l; do o+=("${l/BatchMode=yes/BatchMode=no}"); done < <(guest_ssh_opts)
    exec ssh "${o[@]}" -t "root@$(vm_ip "$name")" "$@"
}

# ── consumers ─────────────────────────────────────────────────────────────

base_dn() { local d=${DOMAIN//./,dc=}; printf 'dc=%s' "$d"; }

# ensure_bind_account NAME: a read-only LDAP system account
# (uid=NAME,cn=sysaccounts,cn=etc,<base>), its password generated into
# secrets/bind-NAME.password.  It can read users and groups but is not a user: no
# login, no Kerberos principal, no password expiry.
ensure_bind_account() {
    local name=$1 dn
    [[ $name =~ ^[a-z][a-z0-9-]{0,31}$ ]] || die "bad account name $name"
    gen_secret "bind-$name.password"
    dn="uid=$name,cn=sysaccounts,cn=etc,$(base_dn)"
    # As root over ldapi, which FreeIPA maps to Directory Manager; the password is
    # in the LDIF on stdin, never in a command line.
    guest_ssh "$SERVER" bash -s <<EOF
set -euo pipefail
sock=ldapi://%2Frun%2Fslapd-${REALM//./-}.socket
if ldapsearch -Q -Y EXTERNAL -H "\$sock" -b "$dn" -s base dn >/dev/null 2>&1; then
    ldapmodify -Q -Y EXTERNAL -H "\$sock" >/dev/null <<'LDIF'
dn: $dn
changetype: modify
replace: userPassword
userPassword: $(secret "bind-$name.password")
LDIF
    echo "updated $dn"
else
    ldapadd -Q -Y EXTERNAL -H "\$sock" >/dev/null <<'LDIF'
dn: $dn
objectClass: account
objectClass: simplesecurityobject
uid: $name
userPassword: $(secret "bind-$name.password")
passwordExpirationTime: 20380119031407Z
nsIdleTimeout: 0
LDIF
    echo "created $dn"
fi
EOF
    log "bind DN $dn; password in $SECRETS/bind-$name.password"
}

cmd_bind_account() {
    load_deployment "$1"
    ensure_bind_account "${2:?usage: freeipa-vm bind-account DEPLOYMENT NAME}"
    add_to_list BIND_ACCOUNTS "$2"
}

# ldap-check: bind over LDAPS with a bind account, as an application would, and
# find a user and the groups it is in through memberOf.  TARGET is a VM of this
# deployment or ssh:[user@]host (an application's machine, on any network the
# servers admit); the CA certificate, the servers' /etc/hosts lines and the bind
# password are sent to it, the password on stdin.
cmd_ldap_check() {
    load_deployment "$1"
    shift
    local bind="" from="" user="" server=$SERVER
    while [ $# -gt 0 ]; do
        case "$1" in
            --bind) bind=$2 ;; --from) from=$2 ;; --user) user=$2 ;; --server) server=$2 ;;
            *) die "ldap-check: unknown option $1" ;;
        esac
        shift 2
    done
    [ -n "$bind" ] || die "usage: freeipa-vm ldap-check DEPLOYMENT --bind NAME [--from TARGET] [--user UID]"
    [ -s "$SECRETS/bind-$bind.password" ] || die "no bind account $bind (freeipa-vm bind-account $DEPLOYMENT $bind)"
    if [ -z "$from" ]; then
        from=$(awk '{print $1}' <<<"${CLIENTS:-}")
        [ -n "$from" ] || die "no client VM to check from; give --from VM or --from ssh:[user@]host"
    fi
    fetch_ca
    local hosts="" s
    for s in $SERVER $REPLICAS; do hosts+="$(vm_ip "$s") $s.$DOMAIN $s;"; done
    printf 'BIND_PW=%q\n' "$(secret "bind-$bind.password")" | send_secrets "$from"
    guest_run "$from" ldap-check.sh SERVER="$server.$DOMAIN" BIND_DN="uid=$bind,cn=sysaccounts,cn=etc,$(base_dn)" \
        BASE_DN="$(base_dn)" CHECK_USER="$user" HOSTS_LINES="${hosts%;}" CA_PEM="$(cat "$WORK/ca.crt")"
}

# nat: open or close the bridge's NAT by hand (dnf upgrade, a new package).
cmd_nat() {
    load_deployment "$1"
    case "${2:-}" in
        open|close) [ "${NAT:-on}" = install ] || die "NAT is '${NAT:-on}' for $DEPLOYMENT, not install"
                    nat_window "$2" ;;
        *) die "usage: freeipa-vm nat DEPLOYMENT open|close" ;;
    esac
    log "NAT on $BRIDGE: $(cli network get "$BRIDGE" ipv4.nat)"
}

cmd_connection() {
    load_deployment "$1"
    shift
    local out="$WORK/connection" bind="" with_admin=no s servers="" ips="" uris=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --out) out=$2; shift 2 ;; --bind) bind=$2; shift 2 ;; --with-admin) with_admin=yes; shift ;;
            *) die "connection: unknown option $1" ;;
        esac
    done
    (umask 077 && mkdir -p "$out")
    chmod 700 "$out"
    fetch_ca
    install -m 0600 "$WORK/ca.crt" "$out/ca.crt"
    for s in $SERVER $REPLICAS; do
        servers+=" $s.$DOMAIN"
        ips+=" $(vm_ip "$s")"
        uris+=" ldaps://$s.$DOMAIN:636"
    done
    (
        umask 077
        cat >"$out/freeipa.env" <<EOF
# FreeIPA deployment $DEPLOYMENT (written by freeipa-vm $FREEIPA_VM_VERSION, $(date -u +%FT%TZ))
IPA_DOMAIN=$DOMAIN
IPA_REALM=$REALM
IPA_SERVERS="$(xargs <<<"$servers")"
IPA_SERVER_IPS="$(xargs <<<"$ips")"
IPA_HOSTS_LINES="$(for s in $SERVER $REPLICAS; do printf '%s %s.%s;' "$(vm_ip "$s")" "$s" "$DOMAIN"; done)"
IPA_BASE_DN=$(base_dn)
IPA_USERS_DN=cn=users,cn=accounts,$(base_dn)
IPA_GROUPS_DN=cn=groups,cn=accounts,$(base_dn)
IPA_LDAP_URIS="$(xargs <<<"$uris")"
IPA_CA_CERT=$out/ca.crt
IPA_WEB_UI=https://$SERVER.$DOMAIN/ipa/ui/
IPA_JSONRPC=https://$SERVER.$DOMAIN/ipa/session/json
IPA_LOGIN_PASSWORD_URL=https://$SERVER.$DOMAIN/ipa/session/login_password
EOF
        if [ -n "$bind" ]; then
            [ -s "$SECRETS/bind-$bind.password" ] || die "no bind account $bind (freeipa-vm bind-account $DEPLOYMENT $bind)"
            install -m 0600 "$SECRETS/bind-$bind.password" "$out/bind.password"
            printf 'IPA_BIND_DN=uid=%s,cn=sysaccounts,cn=etc,%s\nIPA_BIND_PASSWORD_FILE=%s/bind.password\n' \
                "$bind" "$(base_dn)" "$out" >>"$out/freeipa.env"
        fi
        if [ "$with_admin" = yes ]; then
            install -m 0600 "$SECRETS/admin.password" "$out/admin.password"
            printf 'IPA_ADMIN_USER=admin\nIPA_ADMIN_PASSWORD_FILE=%s/admin.password\n' "$out" >>"$out/freeipa.env"
        fi
    )
    log "wrote $out (freeipa.env, ca.crt${bind:+, bind.password}$([ "$with_admin" = yes ] && echo ", admin.password")), mode 0700/0600"
}

# ── verify, status ────────────────────────────────────────────────────────

cmd_verify() {
    load_deployment "$1"
    local s fail=0 ip
    for s in $SERVER $REPLICAS; do
        log "== $s.$DOMAIN: services and healthcheck"
        guest_ssh "$s" 'ipactl status; echo "healthcheck failures:"; ipa-healthcheck --failures-only --output-type human || true' \
            || fail=1
    done
    fetch_ca
    for s in $SERVER $REPLICAS; do
        ip=$(vm_ip "$s")
        log "== $s.$DOMAIN: web UI and JSON-RPC from ${HOST:-this host} (TLS checked against the IPA CA)"
        # The password is in the script on stdin, never in an argument.
        {
            printf 'FQDN=%q IP=%q PW=%q\n' "$s.$DOMAIN" "$ip" "$(secret admin.password)"
            printf 'CA=%q\n' "$(cat "$WORK/ca.crt")"
            cat <<'EOF'
set -euo pipefail
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
printf '%s\n' "$CA" >"$d/ca.crt"
c=(curl -sS --cacert "$d/ca.crt" --resolve "$FQDN:443:$IP")
code=$("${c[@]}" -o /dev/null -w '%{http_code}' "https://$FQDN/ipa/ui/")
echo "GET /ipa/ui/: HTTP $code"
[ "$code" = 200 ]
printf 'user=admin&password=%s' "$PW" | "${c[@]}" -c "$d/jar" -o /dev/null -w 'POST /ipa/session/login_password: HTTP %{http_code}\n' \
    -H "Referer: https://$FQDN/ipa" -H 'Content-Type: application/x-www-form-urlencoded' -H 'Accept: text/plain' \
    --data-binary @- "https://$FQDN/ipa/session/login_password"
unset PW
r=$("${c[@]}" -b "$d/jar" -H "Referer: https://$FQDN/ipa" -H 'Content-Type: application/json' -H 'Accept: application/json' \
    --data '{"method":"ping","params":[[],{}],"id":0}' "https://$FQDN/ipa/session/json")
echo "JSON-RPC ping: $(printf '%s' "$r" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r["error"] or r["result"]["summary"])')"
r=$("${c[@]}" -b "$d/jar" -H "Referer: https://$FQDN/ipa" -H 'Content-Type: application/json' -H 'Accept: application/json' \
    --data '{"method":"user_find","params":[[],{"sizelimit":0}],"id":1}' "https://$FQDN/ipa/session/json")
echo "JSON-RPC user_find: $(printf '%s' "$r" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r["error"] or r["result"]["summary"])')"
EOF
        } | host_sh || fail=1
    done
    [ "$fail" -eq 0 ] || die "verify: some checks failed"
    log "verify: all checks passed"
}

cmd_status() {
    load_deployment "$1"
    printf 'deployment  %s (%s / %s)\nhost        %s via %s, project %s%s\nnetwork     %s%s\n' \
        "$DEPLOYMENT" "$REALM" "$DOMAIN" "${HOST:-this machine}" "$CLI" "$PROJECT" "${TARGET:+, member $TARGET}" \
        "$BRIDGE" "$(case "$(nic_mode)" in
            bridge) printf ' (%s, created by us)' "$SUBNET" ;;
            parent) printf ' (%s, a host bridge we do not manage%s; egress %s)' "$SUBNET" "${MTU:+, MTU $MTU}" "$EGRESS" ;;
        esac)"
    printf 'dns, ca     %s, %s\nstate       %s\n' "$SETUP_DNS" "$SETUP_CA" "$WORK"
    local s k
    for s in $SERVER $REPLICAS $CLIENTS; do
        k=${s//-/_}
        printf '  %-10s %-16s %-8s %s%s%s\n' "$s" "$(vm_ip "$s")" \
            "$(pcli list "^$s\$" -f csv -c s 2>/dev/null || echo '?')" \
            "$(setting "TARGET_$k")" "$([ -z "$(setting "MAC_$k")" ] || printf ' mac %s' "$(setting "MAC_$k")")" \
            "$([ -z "$(setting "EGRESS_MAC_$k")" ] || printf ' egress-mac %s' "$(setting "EGRESS_MAC_$k")")"
    done
    printf 'backups     %s\n' "$(find "$WORK/backups" -name '*.tar.gpg' 2>/dev/null | wc -l)"
}

# ── backups ───────────────────────────────────────────────────────────────

backup_host() { local on=${1:-}; [ -n "$on" ] || on=$(xargs -n1 <<<"$REPLICAS" | tail -n 1); printf '%s' "${on:-$SERVER}"; }

# pull_backup NAME DIR: stream /var/lib/ipa/backup/DIR from NAME, encrypted on arrival.
pull_backup() {
    local name=$1 dir=$2 out
    need gpg
    out="$WORK/backups/$dir-$name.tar.gpg"
    [ -s "$out" ] && { log "already have $out"; return 0; }
    guest_ssh "$name" tar -C /var/lib/ipa/backup -cf - "$dir" \
        | gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-file "$SECRETS/backup.passphrase" \
            --symmetric --cipher-algo AES256 -o "$out.part"
    mv "$out.part" "$out"
    chmod 600 "$out"
    (cd "$WORK/backups" && sha256sum "${out##*/}" >"${out##*/}.sha256")
    log "pulled $dir from $name to $out ($(du -h "$out" | cut -f1), gpg AES256, passphrase $SECRETS/backup.passphrase)"
}

cmd_backup() {
    load_deployment "$1"
    shift
    local on="" dir
    [ "${1:-}" = --on ] && on=$2
    on=$(backup_host "$on")
    log "recording what $on holds (for the restore drill's comparison)"
    local manifest
    manifest=$(admin_run "$on" <<'EOF'
for t in user group host hostgroup hbacrule sudorule service; do
    printf '%s=%s\n' "$t" "$(ipa "$t-find" --sizelimit=0 --pkey-only 2>/dev/null | sed -n 's/^Number of entries returned //p')"
done
printf 'ipa_version=%s\n' "$(rpm -q --qf '%{VERSION}-%{RELEASE}' ipa-server)"
EOF
)
    log "running a full ipa-backup on $on (IPA services there stop for a minute or two)"
    guest_run "$on" backup.sh
    dir=$(guest_ssh "$on" 'cd /var/lib/ipa/backup && ls -1d ipa-full-* | sort | tail -n 1')
    pull_backup "$on" "$dir"
    printf '%s\nserver=%s.%s\n' "$manifest" "$on" "$DOMAIN" >"$WORK/backups/$dir-$on.manifest"
    log "manifest: $(tr '\n' ' ' <"$WORK/backups/$dir-$on.manifest")"
}

cmd_schedule_backups() {
    load_deployment "$1"
    shift
    local on="" cal="*-*-* 03:15:00" keep=7
    while [ $# -gt 0 ]; do
        case "$1" in --on) on=$2 ;; --calendar) cal=$2 ;; --keep) keep=$2 ;; *) die "unknown option $1" ;; esac
        shift 2
    done
    on=$(backup_host "$on")
    guest_run "$on" backup-schedule.sh BACKUP_SCRIPT="$(cat "$FREEIPA_VM_SHARE/guest/backup.sh")" \
        CALENDAR="$cal" KEEP="$keep"
    log "scheduled on $on; copy them off the server with: freeipa-vm pull-backups $DEPLOYMENT"
    log "(a controller timer for that: $FREEIPA_VM_SHARE/systemd/freeipa-vm-pull-backups@.timer)"
}

cmd_pull_backups() {
    load_deployment "$1"
    shift
    local on="" d
    [ "${1:-}" = --on ] && on=$2
    on=$(backup_host "$on")
    for d in $(guest_ssh "$on" 'cd /var/lib/ipa/backup 2>/dev/null && ls -1d ipa-full-* 2>/dev/null | sort'); do
        pull_backup "$on" "$d"
    done
}

# ── restore drill ─────────────────────────────────────────────────────────

# drill_cleanup: delete the drill VMs, bridge and ACL (only those marked ours).
drill_cleanup() {
    local dbr dacl name ip
    dbr=$(drill_bridge)
    dacl="$PROJECT-drill"
    for name in $(pcli list -f csv -c n 2>/dev/null | grep '^drill-' || true); do
        if ours instance "$name"; then
            log "deleting $name"
            pcli delete -f "$name"
            ip=$(vm_ip "$name")
            [ -z "$ip" ] || ssh-keygen -R "$ip" -f "$KNOWN_HOSTS" >/dev/null 2>&1 || true
            save_setting "IP_${name//-/_}" ""
        fi
    done
    if ours network "$dbr"; then log "deleting bridge $dbr"; cli network delete "$dbr" >/dev/null; fi
    if ours acl "$dacl"; then log "deleting network ACL $dacl"; cli network acl delete "$dacl" >/dev/null; fi
}

# Rebuild a server from this code plus a backup, on its own bridge with an ACL
# that drops all traffic to and from the deployment's subnet (the restored server
# has the live one's FQDN and replication agreements, so it must never reach
# them), check what it holds against the backup's manifest, then delete it.
cmd_restore_drill() {
    load_deployment "$1"
    shift
    local file="" keep=no cleanup=no
    while [ $# -gt 0 ]; do
        case "$1" in
            --backup) file=$2; shift 2 ;; --keep) keep=yes; shift ;; --cleanup) cleanup=yes; shift ;;
            *) die "unknown option $1" ;;
        esac
    done
    [ "$BRIDGE_CREATE" = yes ] || [ "$(nic_mode)" = parent ] \
        || die "the restore drill needs a deployment with its own bridge, or on a --parent bridge (and DRILL_SUBNET)"
    if [ "$cleanup" = yes ]; then drill_cleanup; return; fi
    valid_subnet24 "$DRILL_SUBNET" || die "no DRILL_SUBNET recorded"
    [ -n "$file" ] || file=$(find "$WORK/backups" -name '*.tar.gpg' | sort | tail -n 1)
    [ -s "$file" ] || die "no backup to restore (freeipa-vm backup $DEPLOYMENT)"
    (cd "$(dirname "$file")" && sha256sum -c --quiet "${file##*/}.sha256") || die "$file fails its sha256"
    local base dir src fqdn manifest
    base=${file##*/}
    base=${base%.tar.gpg}
    dir=${base%-*}
    src=${base##*-}
    fqdn="$src.$DOMAIN"
    manifest="${file%.tar.gpg}.manifest"
    local dbr dacl dvm dip
    dbr=$(drill_bridge)
    dacl="$PROJECT-drill"
    dvm="drill-$src"
    dip=$(host_ip "$DRILL_SUBNET" 10)
    log "restore drill: $dir (from $src) -> $dvm as $fqdn on $dbr ($DRILL_SUBNET), isolated from $SUBNET"

    # The isolated network.
    check_owner network "$dbr"
    check_owner acl "$dacl"
    if [ -z "$(owner_of network "$dbr")" ]; then
        local r
        for r in $(routes_on_host); do overlaps "$r" "$DRILL_SUBNET" && die "$DRILL_SUBNET overlaps $r on the host"; done
        if is_cluster; then for r in $(cluster_members); do cli network create "$dbr" --target "$r" >/dev/null; done; fi
        cli network create "$dbr" ipv4.address="$(host_ip "$DRILL_SUBNET" 1)/24" ipv4.nat=true ipv6.address=none \
            user.cvcpkg.owner="$OWNER" user.freeipa-vm.deployment="$DEPLOYMENT" >/dev/null
        set_description network "$dbr" "FreeIPA deployment $DEPLOYMENT: restore drill (freeipa-vm)"
    fi
    if [ -z "$(owner_of acl "$dacl")" ]; then
        cli network acl create "$dacl" user.cvcpkg.owner="$OWNER" >/dev/null
    fi
    cli_in network acl edit "$dacl" <<EOF
name: $dacl
description: "FreeIPA deployment $DEPLOYMENT: restore drill, no traffic to or from the live servers"
config:
  user.cvcpkg.owner: "$OWNER"
egress:
- action: reject
  destination: $SUBNET
  state: enabled
- action: allow
  state: enabled
ingress:
- action: drop
  source: $SUBNET
  state: enabled
- action: allow
  state: enabled
EOF
    # On the drill bridge itself (it holds only drill VMs): Incus and LXD 5.0 alike.
    cli network set "$dbr" security.acls="$dacl" security.acls.default.egress.action=allow \
        security.acls.default.ingress.action=allow
    # The drill VM: same FQDN as the backed-up server, fresh image.
    save_setting "IP_${dvm//-/_}" "$dip"
    create_vm "$dvm" "$dip" alma "$(image_ref)" "$CPU" "$MEMORY" "$DISK" "$dbr" drill
    log "isolation check: $dvm must not reach $SERVER ($(vm_ip "$SERVER"))"
    if guest_ssh "$dvm" "timeout 5 bash -c '</dev/tcp/$(vm_ip "$SERVER")/443'" 2>/dev/null; then
        die "the drill VM can reach the live server; stopping before restoring"
    fi
    log "isolation check passed (tcp/443 to the live server refused)"
    log "streaming $base into $dvm"
    gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$SECRETS/backup.passphrase" -d "$file" \
        | guest_ssh "$dvm" 'mkdir -p /var/lib/ipa/backup && tar -C /var/lib/ipa/backup -xf -'
    printf 'DM_PASSWORD=%q\n' "$(secret dm.password)" | send_secrets "$dvm"
    guest_run "$dvm" restore.sh FQDN="$fqdn" IP="$dip" BACKUP="$dir" SETUP_DNS="$SETUP_DNS"
    log "comparing the restored server with the backup's manifest"
    local got
    got=$(admin_run "$dvm" <<'EOF'
for t in user group host hostgroup hbacrule sudorule service; do
    printf '%s=%s\n' "$t" "$(ipa "$t-find" --sizelimit=0 --pkey-only 2>/dev/null | sed -n 's/^Number of entries returned //p')"
done
printf 'ipa_version=%s\n' "$(rpm -q --qf '%{VERSION}-%{RELEASE}' ipa-server)"
# The CA answers a search (serials are random, so there is no "certificate 1");
# Dogtag can take a few minutes to answer after the restart.
ca="ca=FAILED: no answer from the CA"
for _ in $(seq 1 18); do
    n=$(ipa cert-find --sizelimit=5 2>/run/freeipa-vm-ca.err | sed -n 's/^Number of entries returned //p')
    if [ "${n:-0}" -gt 0 ]; then ca="ca=ok"; break; fi
    ca="ca=FAILED: $(tail -n 1 /run/freeipa-vm-ca.err)"
    sleep 10
done
echo "$ca"
EOF
)
    printf '%s\n' "$got" | tee "$LOGS/$(date -u +%Y%m%dT%H%M%SZ)-restore-drill.result" >&2
    local k want have bad=0
    if [ -f "$manifest" ]; then
        while IFS='=' read -r k want; do
            case "$k" in server|ipa_version) continue ;; esac
            have=$(sed -n "s/^$k=//p" <<<"$got")
            if [ "$have" = "$want" ]; then log "  $k: $have (matches)"; else log "  $k: $have, backup had $want"; bad=1; fi
        done <"$manifest"
    else
        warn "no manifest for $base (a scheduled backup, pulled): checking only that the restored server answers"
    fi
    [ "$SETUP_CA" != yes ] || grep -q '^ca=ok' <<<"$got" || bad=1
    if [ "$bad" -ne 0 ]; then
        log "keeping $dvm, $dbr and $dacl for inspection (freeipa-vm ssh $DEPLOYMENT $dvm);"
        log "delete them with: freeipa-vm restore-drill $DEPLOYMENT --cleanup"
        keep=yes
    fi
    [ "$keep" = yes ] || drill_cleanup
    [ "$bad" -eq 0 ] || die "restore drill FAILED: the restored server does not match the backup"
    log "restore drill PASSED"
}

# ── plan, down ────────────────────────────────────────────────────────────

verdict() {
    local o
    o=$(owner_of "$1" "$2")
    if [ -z "$o" ]; then echo "absent"
    elif [ "$o" = "$OWNER" ]; then echo "will be DELETED"
    else echo "NOT created by this deployment (owner: $o): left alone"
    fi
}

cmd_plan() {
    load_deployment "$1"
    local dbr
    dbr=$(drill_bridge)
    echo "freeipa-vm down $DEPLOYMENT deletes, on ${HOST:-this host} ($CLI):"
    echo "  project $PROJECT: $(verdict project "$PROJECT")"
    if [ "$(owner_of project "$PROJECT")" = "$OWNER" ]; then
        local name state type
        # fd 3: over SSH, the verdict's own calls would otherwise read the list.
        while IFS=, read -r name state type <&3; do
            [ -n "$name" ] || continue
            echo "    instance $name ($type, $state), its disk and snapshots: $(verdict instance "$name" </dev/null)"
        done 3< <(pcli list -f csv -c n,s,t)
        echo "    images: $(pcli image list -f csv -c l,f,d | awk -F, '{print ($1 != "" ? $1 : $2) " (" $3 ")"}' | paste -sd' ' -)"
    fi
    echo "  network ACL $(acl_name): $(verdict acl "$(acl_name)")"
    echo "  network ACL $PROJECT-drill: $(verdict acl "$PROJECT-drill")"
    if [ "$BRIDGE_CREATE" = yes ]; then echo "  bridge $BRIDGE ($SUBNET): $(verdict network "$BRIDGE")"; else echo "  network $BRIDGE: not ours, left alone"; fi
    echo "  bridge $dbr (restore drills): $(verdict network "$dbr")"
    echo "  seed ISOs in the host's cache: ~/.cache/freeipa-vm/seeds/$DEPLOYMENT"
    echo "Every user, group, host, rule, certificate and key in this FreeIPA domain is lost"
    echo "unless backed up; machines enrolled in it stop authenticating against it."
    local n
    n=$(find "$WORK/backups" -name '*.tar.gpg' 2>/dev/null | wc -l)
    echo "Backups here: $n in $WORK/backups$( [ "$n" -gt 0 ] && printf ' (latest %s)' "$(find "$WORK/backups" -name '*.tar.gpg' | sort | tail -n 1 | xargs basename)")."
    echo "Kept: $WORK (secrets, backups, logs) unless --purge; the image cache on the host."
}

cmd_down() {
    load_deployment "$1"
    shift
    local yes=no purge=no
    while [ $# -gt 0 ]; do
        case "$1" in -y|--yes) yes=yes ;; --purge) purge=yes ;; *) die "down: unknown option $1" ;; esac
        shift
    done
    cmd_plan "$DEPLOYMENT"
    [ "$purge" = no ] || echo "--purge: ALSO deletes $WORK: the secrets and every backup in it, for good."
    if [ "$yes" != yes ]; then
        [ -t 0 ] || die "not confirmed: re-run with --yes"
        confirm "Delete all of this?" || { log "not confirmed; nothing deleted"; exit 1; }
    fi
    local dbr name
    dbr=$(drill_bridge)
    if ours project "$PROJECT"; then
        local foreign=0
        for name in $(pcli list -f csv -c n); do
            if ours instance "$name"; then
                log "deleting instance $name"
                pcli delete -f "$name"
            else
                log "leaving instance $name alone: not ours"
                foreign=1
            fi
        done
        for name in $(pcli image list -f csv -c f); do pcli image delete "$name"; done
        for name in $(pcli profile list -f csv | cut -d, -f1); do [ "$name" = default ] || pcli profile delete "$name"; done
        if [ "$foreign" -eq 0 ]; then
            log "deleting project $PROJECT"
            cli project delete "$PROJECT"
        else
            warn "project $PROJECT kept: it holds instances that are not ours"
        fi
    elif [ -n "$(owner_of project "$PROJECT")" ]; then
        log "leaving project $PROJECT alone: not ours"
    fi
    # Bridges first: on LXD a bridge refers to its ACL.
    for name in "$BRIDGE" "$dbr"; do
        [ "$name" != "$BRIDGE" ] || [ "$BRIDGE_CREATE" = yes ] || continue
        if ours network "$name"; then log "deleting bridge $name"; cli network delete "$name"; fi
    done
    for name in "$(acl_name)" "$PROJECT-drill"; do
        if ours acl "$name"; then log "deleting network ACL $name"; cli network acl delete "$name"; fi
    done
    host_sh "$DEPLOYMENT" <<'EOF'
rm -rf "${FREEIPA_VM_HOST_CACHE:-$HOME/.cache/freeipa-vm}/seeds/$1"
EOF
    if [ "$purge" = yes ]; then
        log "deleting $WORK"
        rm -rf "$WORK"
    else
        local s
        for s in $SERVER $REPLICAS $CLIENTS; do ssh-keygen -R "$(vm_ip "$s")" -f "$KNOWN_HOSTS" >/dev/null 2>&1 || true; done
        save_setting REPLICAS ""
        save_setting CLIENTS ""
        log "kept $WORK (secrets, backups, logs); \`freeipa-vm up $DEPLOYMENT\` rebuilds from it"
    fi
    log "down: done"
}
