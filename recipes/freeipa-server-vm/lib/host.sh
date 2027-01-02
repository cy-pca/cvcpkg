# shellcheck shell=bash disable=SC2153  # settings come from deployment.env
# freeipa-vm: the hypervisor host (Incus or LXD), local or reached over SSH.
#
# HOST empty: the incus/lxc client and any host-side files are on this machine.
# HOST user@host: every client call and host-side step runs there over SSH, and
# the controller reaches the VMs with that host as an SSH jump host.  Secrets
# never go to the host: they travel from the controller to a VM over SSH stdin.
#
# Every object freeipa-vm creates (project, bridge, ACL, instance) carries
# user.cvcpkg.owner=$OWNER.  An object with one of our names but without our
# marker is never adopted, changed or deleted.

CLI_TIMEOUT=${FREEIPA_VM_CLI_TIMEOUT:-1200}

host_ssh_opts=(-o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=30)

# host_sh [ARGS...]: run a bash script (stdin) on the host.
host_sh() {
    if [ -n "$HOST" ]; then
        ssh "${host_ssh_opts[@]}" "$HOST" bash -s -- "$@"
    else
        bash -s -- "$@"
    fi
}

# cli ARGS...: the incus/lxc client on the host, with stdin from /dev/null.
# `init`, `project create`, `network create` and friends read a YAML config from
# stdin when it is not a terminal, so an inherited pipe that never closes (a CI
# step, a hook, a caller's while-read loop) would hang them.  cli_in passes stdin
# through, for the calls that read it (edit, config set KEY -).
cli() { cli_in "$@" </dev/null; }
cli_in() {
    if [ -n "$HOST" ]; then
        with_timeout ssh "${host_ssh_opts[@]}" "$HOST" "$(printf '%q ' "$CLI" "$@")"
    else
        with_timeout "$CLI" "$@"
    fi
}
# with_timeout CMD...: CLI_TIMEOUT seconds where timeout(1) exists (macOS has none).
with_timeout() {
    if command -v timeout >/dev/null 2>&1; then timeout "$CLI_TIMEOUT" "$@"; else "$@"; fi
}

# Project-scoped and cluster-aware variants.
pcli() { cli "$@" --project "$PROJECT"; }
pcli_in() { cli_in "$@" --project "$PROJECT"; }

detect_cli() {
    local c
    if [ -n "$HOST" ]; then
        for c in incus lxc; do
            # shellcheck disable=SC2029  # $c is expanded here on purpose
            ssh "${host_ssh_opts[@]}" "$HOST" "command -v $c" >/dev/null 2>&1 && { printf '%s' "$c"; return; }
        done
    else
        for c in incus lxc; do command -v "$c" >/dev/null 2>&1 && { printf '%s' "$c"; return; }; done
    fi
    die "neither incus nor lxc found on ${HOST:-this machine}"
}

is_cluster() { cli cluster list -f csv >/dev/null 2>&1; }
cluster_members() { cli cluster list -f csv | cut -d, -f1; }

# owner_of KIND NAME: its user.cvcpkg.owner, "-" if unset, "" if absent.
# KIND: project, network, acl, instance (in $PROJECT).
owner_of() {
    local kind=$1 name=$2 v
    case "$kind" in
        project) cli project show "$name" >/dev/null 2>&1 || return 0
                 v=$(cli project get "$name" user.cvcpkg.owner) ;;
        network) cli network show "$name" >/dev/null 2>&1 || return 0
                 v=$(cli network get "$name" user.cvcpkg.owner) ;;
        acl)     cli network acl show "$name" >/dev/null 2>&1 || return 0
                 v=$(cli network acl get "$name" user.cvcpkg.owner) ;;
        instance) pcli config show "$name" >/dev/null 2>&1 || return 0
                 v=$(pcli config get "$name" user.cvcpkg.owner) ;;
        *) die "owner_of: unknown kind $kind" ;;
    esac
    printf '%s\n' "${v:--}"
}

# check_owner KIND NAME: refuse an existing object that is not ours.
check_owner() {
    local o
    o=$(owner_of "$1" "$2")
    [ -z "$o" ] || [ "$o" = "$OWNER" ] \
        || die "$1 $2 already exists and was not created by this deployment (owner: $o); refusing to touch it"
}

ours() { [ "$(owner_of "$1" "$2")" = "$OWNER" ]; }

# set_description KIND NAME TEXT (show | edit: LXD 5.0 has no `set --property`).
set_description() {
    cli "$1" show "$2" | sed "s|^description:.*|description: \"$3\"|" | cli_in "$1" edit "$2"
}

ensure_project() {
    check_owner project "$PROJECT"
    if [ -z "$(owner_of project "$PROJECT")" ]; then
        log "creating project $PROJECT"
        cli project create "$PROJECT" -c features.images=true -c features.profiles=true \
            -c user.cvcpkg.owner="$OWNER" >/dev/null
        cli project set "$PROJECT" user.freeipa-vm.deployment="$DEPLOYMENT"
        set_description project "$PROJECT" "FreeIPA deployment $DEPLOYMENT (freeipa-vm). Delete with: freeipa-vm down $DEPLOYMENT"
    fi
    if ! pcli profile device show default 2>/dev/null | grep -q '^root:'; then
        pcli profile device add default root disk path=/ pool="$POOL" >/dev/null
    fi
}

# routes_on_host: the host's IPv4 routes (prefixes), one per line.
routes_on_host() {
    # Every IPv4 prefix in the routing table (blackhole, unreachable and other
    # typed routes included) and every address on an interface.
    host_sh <<'EOF'
{ ip -4 -o route show table all; ip -4 -o addr show; } | tr ' ' '\n' \
    | grep -E '^[0-9]{1,3}(\.[0-9]{1,3}){3}(/[0-9]{1,2})?$' | sort -u
EOF
}

# nic_mode: bridge (one freeipa-vm creates), network (an existing managed one) or
# parent (a host bridge Incus/LXD doesn't manage; static addresses plus an egress NIC).
nic_mode() {
    if [ -n "${NIC_MODE:-}" ]; then printf '%s' "$NIC_MODE"
    elif [ "$BRIDGE_CREATE" = yes ]; then printf bridge
    else printf network
    fi
}

# drill_bridge: the restore drill's bridge.  On a --parent deployment it is named
# after the deployment (fipa-*), as a bridge freeipa-vm creates would be, not
# after a shared bridge it doesn't own.
drill_bridge() {
    if [ "$(nic_mode)" = parent ]; then printf '%.13s' "fipa-$DEPLOYMENT"; else printf '%.13s' "$BRIDGE"; fi
    printf 'd0'
}

ensure_bridge() {
    if [ "$BRIDGE_CREATE" != yes ]; then
        cli network show "$BRIDGE" >/dev/null 2>&1 || die "network $BRIDGE does not exist on the host"
        return 0
    fi
    check_owner network "$BRIDGE"
    if [ -z "$(owner_of network "$BRIDGE")" ]; then
        local r gw
        gw=$(host_ip "$SUBNET" 1)
        for r in $(routes_on_host); do
            overlaps "$r" "$SUBNET" && die "$SUBNET overlaps $r, which is already routed or assigned on the host"
        done
        local nat=true
        [ "${NAT:-on}" = on ] || nat=false
        log "creating bridge $BRIDGE ($SUBNET, NAT ${NAT:-on})"
        if is_cluster; then
            local m
            for m in $(cluster_members); do cli network create "$BRIDGE" --target "$m" >/dev/null; done
        fi
        cli network create "$BRIDGE" ipv4.address="$gw/24" ipv4.nat="$nat" ipv6.address=none \
            ipv4.dhcp.ranges="$(host_ip "$SUBNET" 200)-$(host_ip "$SUBNET" 250)" \
            user.cvcpkg.owner="$OWNER" user.freeipa-vm.deployment="$DEPLOYMENT" >/dev/null
        set_description network "$BRIDGE" "FreeIPA deployment $DEPLOYMENT (freeipa-vm)"
    fi
}

# nat_window open|close: with NAT=install, the bridge masquerades only while
# freeipa-vm installs packages (up, replica, client); the VMs are offline the rest
# of the time.  DNS still resolves through the bridge's dnsmasq on the host.
nat_window() {
    [ "$BRIDGE_CREATE" = yes ] && [ "${NAT:-on}" = install ] || return 0
    local want=false
    [ "$1" = open ] && want=true
    if [ "$(cli network get "$BRIDGE" ipv4.nat 2>/dev/null)" != "$want" ]; then
        log "NAT on $BRIDGE: $([ "$want" = true ] && echo on || echo off)"
        cli network set "$BRIDGE" ipv4.nat="$want"
    fi
}

# private_except SUBNET: the private, shared and link-local ranges minus SUBNET,
# comma-separated (an ACL rule's destination).
private_except() {
    python3 -I -c '
import ipaddress, sys
net = ipaddress.ip_network(sys.argv[1])
out = []
for b in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"):
    b = ipaddress.ip_network(b)
    out += list(b.address_exclude(net)) if net.subnet_of(b) else [b]
print(",".join(str(n) for n in sorted(out)))' "$1"
}

# ensure_acl: the deployment's ACL, on every VM it creates (Incus: each NIC;
# LXD 5.0: the whole bridge).  Ingress: the deployment's own subnet (the host's
# address there included) and each INGRESS_ALLOW entry (CIDR, or
# CIDR:tcp/636,tcp/443); everything else is rejected.  With ISOLATE=yes, egress
# to every other private, shared or link-local range is rejected too, so a VM
# reaches only its own /24 and (while NAT is on) the internet.
acl_name() { printf '%s-ingress' "$PROJECT"; }
acl_wanted() { [ "${ISOLATE:-no}" = yes ] || [ -n "${INGRESS_ALLOW:-}" ] || ours acl "$(acl_name)"; }
ensure_acl() {
    local acl entry src ports p proto port
    acl=$(acl_name)
    acl_wanted || return 0
    check_owner acl "$acl"
    if [ -z "$(owner_of acl "$acl")" ]; then
        log "creating network ACL $acl"
        cli network acl create "$acl" user.cvcpkg.owner="$OWNER" >/dev/null
    fi
    # Rebuild the rules from the settings, so a changed setting converges.
    {
        printf 'name: %s\ndescription: "FreeIPA deployment %s: who may reach its VMs, and where they may go"\n' "$acl" "$DEPLOYMENT"
        printf 'config:\n  user.cvcpkg.owner: "%s"\n' "$OWNER"
        if [ "${ISOLATE:-no}" = yes ] && valid_subnet24 "${SUBNET:-}"; then
            printf 'egress:\n- action: reject\n  description: "private, shared and link-local ranges other than %s"\n' "$SUBNET"
            printf '  destination: %s\n  state: enabled\n' "$(private_except "$SUBNET")"
        else
            printf 'egress: []\n'
        fi
        printf 'ingress:\n'
        printf -- '- action: allow\n  source: %s\n  state: enabled\n' "${SUBNET:-0.0.0.0/0}"
        for entry in $INGRESS_ALLOW; do
            src=${entry%%:*}
            if [ "$src" = "$entry" ]; then
                printf -- '- action: allow\n  source: %s\n  state: enabled\n' "$src"
                continue
            fi
            ports=${entry#*:}
            for p in ${ports//,/ }; do
                proto=${p%%/*} port=${p#*/}
                printf -- '- action: allow\n  source: %s\n  protocol: %s\n  destination_port: "%s"\n  state: enabled\n' \
                    "$src" "$proto" "$port"
            done
        done
    } | cli_in network acl edit "$acl"
    if [ "$CLI" != incus ]; then
        # LXD 5.0 applies ACLs per bridge, not per NIC: it then covers every VM on it.
        [ "$BRIDGE_CREATE" = yes ] || die "an ACL on LXD needs a bridge freeipa-vm created (ACLs apply per bridge there)"
        cli network set "$BRIDGE" security.acls="$acl" security.acls.default.ingress.action=reject \
            security.acls.default.egress.action=allow
    else
        # VMs made before the ACL existed get it too.
        local name
        for name in $(pcli list -f csv -c n 2>/dev/null); do
            case "$name" in drill-*) continue ;; esac
            ours instance "$name" </dev/null || continue
            [ "$(pcli config device get "$name" eth0 security.acls 2>/dev/null </dev/null)" = "$acl" ] && continue
            pcli config device set "$name" eth0 security.acls="$acl" security.acls.default.ingress.action=reject \
                security.acls.default.egress.action=allow </dev/null
        done
    fi
}

# ── Images ────────────────────────────────────────────────────────────────

# image_ref: the image alias to create servers from, importing the pinned
# AlmaLinux GenericCloud image into the project first if needed.
image_ref() {
    if [ -n "${IMAGE:-}" ]; then printf '%s' "$IMAGE"; return; fi
    # shellcheck source=/dev/null
    . "$FREEIPA_VM_SHARE/images.env"
    local url sha file alias
    case "$IMAGE_ARCH" in
        x86_64_v2) url=$ALMALINUX_X86_64_V2_URL sha=$ALMALINUX_X86_64_V2_SHA256 ;;
        x86_64)    url=$ALMALINUX_X86_64_URL sha=$ALMALINUX_X86_64_SHA256 ;;
        *) die "image arch $IMAGE_ARCH: use x86_64_v2 or x86_64" ;;
    esac
    file=${url##*/}
    alias="almalinux-$ALMALINUX_VERSION-genericcloud-${IMAGE_ARCH//_/-}"
    if pcli image show "$alias" >/dev/null 2>&1; then printf '%s' "$alias"; return; fi
    log "fetching $file on ${HOST:-this host} (sha256 $sha)"
    local paths
    paths=$(host_sh "$url" "$sha" "$file" "AlmaLinux $ALMALINUX_VERSION GenericCloud $IMAGE_ARCH" <<'EOF'
set -euo pipefail
url=$1 sha=$2 file=$3 desc=$4
cache=${FREEIPA_VM_HOST_CACHE:-$HOME/.cache/freeipa-vm}/images
mkdir -p "$cache"
cd "$cache"
if ! echo "$sha  $file" | sha256sum -c --status - 2>/dev/null; then
    for _ in $(seq 1 20); do curl -fsSL -C - -o "$file.part" "$url" && break; sleep 3; done
    echo "$sha  $file.part" | sha256sum -c --status - || { echo "sha256 mismatch for $file" >&2; exit 1; }
    mv "$file.part" "$file"
fi
meta=$file.metadata.tar.xz
if [ ! -s "$meta" ]; then
    d=$(mktemp -d)
    printf 'architecture: x86_64\ncreation_date: %s\nproperties:\n  description: "%s"\n  os: almalinux\n  variant: cloud\n' \
        "$(date +%s)" "$desc" >"$d/metadata.yaml"
    tar -C "$d" -cJf "$meta" metadata.yaml
    rm -rf "$d"
fi
printf '%s\n%s\n' "$cache/$meta" "$cache/$file"
EOF
)
    local meta disk
    meta=$(sed -n 1p <<<"$paths") disk=$(sed -n 2p <<<"$paths")
    log "importing it into project $PROJECT as $alias"
    pcli image import "$meta" "$disk" --alias "$alias" >/dev/null
    printf '%s' "$alias"
}

# ── Instances ─────────────────────────────────────────────────────────────

# user_data NAME FQDN IP: cloud-config for a new VM: the controller's public
# key for root, the host name, /etc/hosts and the VM's SSH host key, generated
# on the controller so it can be pinned before the VM ever answers.  That key is
# the only secret in a seed, and the seed is removed after the first boot
# (finish_first_boot).
user_data() {
    local name=$1 fqdn=$2 ip=$3 kind=${4:-alma} hk="$SECRETS/ssh/host-$1"
    cat <<EOF
#cloud-config
hostname: $name
fqdn: $fqdn
prefer_fqdn_over_hostname: true
manage_etc_hosts: false
disable_root: false
ssh_pwauth: false
users:
  - name: root
    lock_passwd: false
    ssh_authorized_keys:
      - $(cat "$SSH_KEY.pub")
ssh_deletekeys: true
ssh_keys:
  ed25519_private: |
$(sed 's/^/    /' "$hk")
  ed25519_public: $(cat "$hk.pub")
write_files:
  - path: /etc/hosts
    permissions: "0644"
    content: |
      127.0.0.1 localhost localhost.localdomain
      ::1 localhost localhost.localdomain
      $ip $fqdn $name
EOF
    # images.linuxcontainers.org's Ubuntu/Debian cloud images have no SSH server
    # (Incus users reach them with `incus exec`); the vendor clouds' images do.
    if [ "$kind" != alma ]; then printf 'packages:\n  - openssh-server\n'; fi
    # A locked root ("!" in shadow) is refused by some sshd builds even with a key:
    # leave root with no usable password instead ("*").
    printf 'bootcmd:\n  - [usermod, -p, "*", root]\n'
}

# new_host_key NAME IP: generate NAME's SSH host key and pin it for IP.
new_host_key() {
    local name=$1 ip=$2 hk="$SECRETS/ssh/host-$1"
    rm -f "$hk" "$hk.pub"
    ssh-keygen -q -t ed25519 -N '' -C "root@$name.$DOMAIN" -f "$hk"
    touch "$KNOWN_HOSTS"
    ssh-keygen -R "$ip" -f "$KNOWN_HOSTS" >/dev/null 2>&1 || true
    rm -f "$KNOWN_HOSTS.old"
    printf '%s %s\n' "$ip" "$(cut -d' ' -f1,2 "$hk.pub")" >>"$KNOWN_HOSTS"
}

# network_config MAC IP EGRESS_MAC: cloud-init network config (v2) for a VM on a
# --parent bridge: the primary NIC static (no gateway, no DHCP: nobody serves it
# for us there), the egress NIC by DHCP, which brings the default route and the
# resolver.  Both are matched by MAC, since a VM's NICs are named by PCI slot.
network_config() {
    printf 'version: 2\nethernets:\n'
    printf '  primary:\n    match:\n      macaddress: "%s"\n    dhcp4: false\n    dhcp6: false\n    addresses: [%s/24]\n' "$1" "$2"
    if [ -n "${MTU:-}" ]; then printf '    mtu: %s\n' "$MTU"; fi
    printf '  egress:\n    match:\n      macaddress: "%s"\n    dhcp4: true\n    dhcp6: false\n' "$3"
}

# ensure_mac NAME KEY: record a random MAC as MAC_<name> or EGRESS_MAC_<name>
# unless one is recorded.  Call it directly, not in $(...): save_setting sets the
# variable in the calling shell, which later steps (the install's QUIET_MAC) read.
ensure_mac() {
    local k="${2}_${1//-/_}"
    [ -n "$(setting "$k")" ] || save_setting "$k" "$(random_mac)"
}

# make_seed_iso NAME FQDN IP [KIND [NETWORK_CONFIG]]: a NoCloud seed ISO on the host;
# prints its path.  Used where the server has no cloud-init:config disk (LXD 5.0):
# EL10 kernels have no 9p, so LXD's agent drive (and the user-data in it) never mounts.
make_seed_iso() {
    local name=$1 fqdn=$2 ip=$3 d iso mk
    local -a files
    for mk in genisoimage mkisofs xorriso; do command -v "$mk" >/dev/null && break; mk=; done
    [ -n "$mk" ] || die "an LXD host needs genisoimage, mkisofs or xorriso on the controller to build the cloud-init seed"
    d=$(mktemp -d)
    user_data "$name" "$fqdn" "$ip" "${4:-alma}" >"$d/user-data"
    printf 'instance-id: %s-%s\nlocal-hostname: %s\n' "$name" "$(date +%s)" "$fqdn" >"$d/meta-data"
    files=("$d/user-data" "$d/meta-data")
    if [ -n "${5:-}" ]; then printf '%s\n' "$5" >"$d/network-config"; files+=("$d/network-config"); fi
    iso="$d/seed.iso"
    if [ "$mk" = xorriso ]; then
        xorriso -as mkisofs -quiet -o "$iso" -V cidata -J -R "${files[@]}" 2>/dev/null
    else
        "$mk" -quiet -output "$iso" -volid cidata -joliet -rock "${files[@]}"
    fi
    local dest
    dest=$(host_sh "$DEPLOYMENT" "$name" <<'EOF'
d=${FREEIPA_VM_HOST_CACHE:-$HOME/.cache/freeipa-vm}/seeds/$1
mkdir -p "$d" && chmod 700 "$d" && printf '%s/%s.iso\n' "$d" "$2"
EOF
)
    if [ -n "$HOST" ]; then
        scp -q "${host_ssh_opts[@]}" "$iso" "$HOST:$dest"
    else
        cp "$iso" "$dest"
    fi
    rm -rf "$d"
    printf '%s' "$dest"
}

# create_vm NAME IP KIND IMAGE: create and start a VM unless it exists (ours).
# KIND: alma (vendor GenericCloud: secure boot off, NoCloud seed disk) or
# cloudimg (an image with Incus/LXD cloud-init support, e.g. ubuntu).
create_vm() {
    local name=$1 ip=$2 kind=$3 image=$4 fqdn="$1.$DOMAIN" cpu=${5:-$CPU} mem=${6:-$MEMORY} disk=${7:-$DISK} nic_net=${8:-$BRIDGE}
    check_owner instance "$name"
    if [ -n "$(owner_of instance "$name")" ]; then
        log "instance $name exists (ours)"
        [ "$(pcli list "^$name\$" -f csv -c s)" = RUNNING ] || pcli start "$name"
        [ ! -f "$SECRETS/ssh/host-$name" ] || finish_first_boot "$name"
        return 0
    fi
    # The VM's cluster member: its own (replica/client --target), else the deployment's.
    local member
    member=$(setting "TARGET_${name//-/_}")
    [ -n "$member" ] || member=${TARGET:-}
    local -a t=()
    if [ -n "$member" ]; then t=(--target "$member"); fi
    # On a --parent bridge (never for a drill, which has its own bridge) the VM gets
    # a bridged NIC with a static address and an egress NIC, both with recorded MACs.
    local parent=no netcfg="" mac="" emac=""
    if [ "${9:-}" != drill ] && [ "$(nic_mode)" = parent ]; then
        parent=yes
        cli network show "$nic_net" ${t[@]+"${t[@]}"} 2>/dev/null | grep -q '^type: bridge' \
            || die "$nic_net is not a bridge on ${member:-the host}"
        ensure_mac "$name" MAC
        ensure_mac "$name" EGRESS_MAC
        mac=$(setting "MAC_${name//-/_}")
        emac=$(setting "EGRESS_MAC_${name//-/_}")
        netcfg=$(network_config "$mac" "$ip" "$emac")
    fi
    log "creating VM $name ($fqdn, $ip, $cpu vCPU, $mem, $disk) from $image${member:+ on $member}"
    local -a c=(-c limits.cpu="$cpu" -c limits.memory="$mem" -c user.cvcpkg.owner="$OWNER"
        -c user.freeipa-vm.deployment="$DEPLOYMENT")
    [ "$kind" = alma ] && c+=(-c security.secureboot=false)
    pcli init "$image" "$name" --vm ${t[@]+"${t[@]}"} "${c[@]}" -d root,size="$disk" >/dev/null
    local -a nic
    if [ "$parent" = yes ]; then
        nic=(nic nictype=bridged parent="$nic_net" name=eth0 hwaddr="$mac")
        if [ -n "${MTU:-}" ]; then nic+=(mtu="$MTU"); fi
        local -a eg
        case "${EGRESS:-}" in
            macvlan:*) eg=(nic nictype=macvlan parent="${EGRESS#macvlan:}" name=eth1 hwaddr="$emac") ;;
            network:*) eg=(nic network="${EGRESS#network:}" name=eth1 hwaddr="$emac") ;;
            *) die "EGRESS=${EGRESS:-}: give macvlan:IFACE or network:NAME" ;;
        esac
        pcli config device add "$name" egress "${eg[@]}" >/dev/null
    else
        nic=(nic network="$nic_net" name=eth0)
        [ -n "$ip" ] && nic+=(ipv4.address="$ip")
        [ -z "$(setting "MAC_${name//-/_}")" ] || nic+=(hwaddr="$(setting "MAC_${name//-/_}")")
    fi
    # Incus can put an ACL on one NIC; LXD 5.0 only on a whole bridge (ensure_acl).
    if [ "${9:-}" != drill ] && [ "$parent" = no ] && [ "$CLI" = incus ] && ours acl "$(acl_name)"; then
        nic+=(security.acls="$(acl_name)" security.acls.default.ingress.action=reject
              security.acls.default.egress.action=allow)
    fi
    pcli config device add "$name" eth0 "${nic[@]}" >/dev/null
    new_host_key "$name" "$ip"
    # The seed carries the host's private key, so it never goes on a command line.
    if [ "$CLI" = lxc ]; then
        # LXD 5.0 has no cloud-init:config disk, and EL10 kernels have no 9p for its
        # agent drive: give every VM a NoCloud ISO instead.
        pcli config device add "$name" seed disk source="$(make_seed_iso "$name" "$fqdn" "$ip" "$kind" "$netcfg")" >/dev/null
    else
        user_data "$name" "$fqdn" "$ip" "$kind" | pcli_in config set "$name" cloud-init.user-data -
        if [ -n "$netcfg" ]; then printf '%s\n' "$netcfg" | pcli_in config set "$name" cloud-init.network-config -; fi
        if [ "$kind" = alma ]; then pcli config device add "$name" seed disk source=cloud-init:config >/dev/null; fi
    fi
    pcli start "$name"
    finish_first_boot "$name"
}

vm_ip() { setting "IP_${1//-/_}"; }

# finish_first_boot NAME: once NAME answers SSH with its pinned host key,
# switch cloud-init off in it (its job is done, and a later boot without the seed
# must not regenerate the host keys), then remove the seed and the controller's
# copy of the host's private key.
finish_first_boot() {
    local name=$1 hk="$SECRETS/ssh/host-$1" src
    wait_ssh "$name"
    guest_ssh "$name" 'touch /etc/cloud/cloud-init.disabled'
    src=$(pcli config device get "$name" seed source 2>/dev/null || true)
    if [ -n "$src" ]; then
        if ! pcli config device remove "$name" seed >/dev/null 2>&1; then
            # LXD 5.0 cannot hot-unplug a VM's disk: remove it while stopped.
            log "$name: removing the seed needs a restart"
            pcli stop "$name"
            pcli config device remove "$name" seed >/dev/null
            pcli start "$name"
            wait_ssh "$name"
        fi
        if [ "$src" != cloud-init:config ]; then
            host_sh "$src" <<'EOF'
case $1 in */freeipa-vm/seeds/*) rm -f "$1" ;; esac
EOF
        fi
    fi
    pcli config unset "$name" cloud-init.user-data 2>/dev/null || true
    pcli config unset "$name" cloud-init.network-config 2>/dev/null || true
    rm -f "$hk"
    log "$name: first boot done; seed removed, host key pinned"
}

# set_dns_forwarding: point the bridge's dnsmasq at the IPA DNS servers for the
# IPA domain, so every VM on the bridge resolves it with the DHCP-given resolver.
set_dns_forwarding() {
    [ "$BRIDGE_CREATE" = yes ] && [ "$SETUP_DNS" = yes ] || return 0
    local raw="" s
    for s in $SERVER $REPLICAS; do raw+="server=/$DOMAIN/$(vm_ip "$s")"$'\n'; done
    cli network set "$BRIDGE" raw.dnsmasq="$raw"
}
