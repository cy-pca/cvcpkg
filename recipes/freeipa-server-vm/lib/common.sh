# shellcheck shell=bash disable=SC2034  # variables used by the other libraries
# freeipa-vm: logging, deployment settings and secrets.  Sourced by bin/freeipa-vm.
#
# A deployment is one FreeIPA domain: its servers (a primary and any replicas),
# its test clients and the Incus/LXD objects that hold them.  Its state lives on
# the controller (the machine that runs freeipa-vm) in one directory:
#
#   $FREEIPA_VM_HOME/<deployment>/       (default ~/.local/share/freeipa-vm, mode 0700)
#     deployment.env      settings (no secrets), written by `init`, updated as VMs are added
#     secrets/            0700: admin.password, dm.password, backup.passphrase, bind-*.password,
#                         ssh/id_ed25519 (the controller's key into every VM); all 0600
#     ssh/known_hosts     each VM's host key, checked against the hypervisor's console log
#     backups/            ipa-backup archives pulled off the server, gpg-encrypted
#     connection/         what a consumer needs (CA certificate, URIs; optional bind password)
#     logs/               the output of every guest step (secrets are never written there)

FREEIPA_VM_VERSION=0.3.0

log() { printf '[freeipa-vm] %s\n' "$*" >&2; }
warn() { log "WARNING: $*"; }
die() { log "ERROR: $*"; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 not found on PATH${2:+ ($2)}"; }

valid_name() { [[ $1 =~ ^[a-z][a-z0-9-]{0,30}$ ]]; }

state_root() { printf '%s\n' "${FREEIPA_VM_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/freeipa-vm}"; }

# set_paths NAME: the paths of deployment NAME (it need not exist yet).
set_paths() {
    DEPLOYMENT=$1
    valid_name "$DEPLOYMENT" || die "bad deployment name '$DEPLOYMENT' (a-z, 0-9 and -, at most 31)"
    WORK="$(state_root)/$DEPLOYMENT"
    SETTINGS="$WORK/deployment.env"
    SECRETS="$WORK/secrets"
    LOGS="$WORK/logs"
    SSH_KEY="$SECRETS/ssh/id_ed25519"
    KNOWN_HOSTS="$WORK/ssh/known_hosts"
}

# load_deployment NAME: set_paths plus the recorded settings.
load_deployment() {
    set_paths "$1"
    [ -f "$SETTINGS" ] || die "no deployment '$DEPLOYMENT' in $(state_root) (create it with: freeipa-vm init $DEPLOYMENT ...)"
    # shellcheck source=/dev/null
    . "$SETTINGS"
}

# save_setting KEY VALUE: record KEY in deployment.env (replacing an earlier value).
save_setting() {
    local key=$1 value=$2 tmp
    tmp=$(mktemp "$WORK/.deployment.env.XXXXXX")
    if [ -f "$SETTINGS" ]; then grep -v "^${key}=" "$SETTINGS" >"$tmp" || true; fi
    printf '%s=%q\n' "$key" "$value" >>"$tmp"
    chmod 600 "$tmp"
    mv "$tmp" "$SETTINGS"
    printf -v "$key" '%s' "$value"
}

# setting KEY: a recorded value, or empty.
setting() { local v="${!1-}"; printf '%s' "$v"; }

# gen_secret NAME: create secrets/NAME (32 random letters and digits, 0600, no
# newline) unless it exists.  FREEIPA_VM_SECRET_HOOK, if set, is run afterwards
# as `hook store <deployment> <name> <file>` so a password manager can take a copy.
gen_secret() {
    local f="$SECRETS/$1" v
    [ -s "$f" ] && return 0
    v=$(LC_ALL=C tr -dc 'A-Za-z0-9' < <(head -c 4096 /dev/urandom) | cut -c1-32)
    [ ${#v} -eq 32 ] || die "could not generate a secret"
    (umask 077 && printf '%s' "$v" >"$f")
    if [ -n "${FREEIPA_VM_SECRET_HOOK:-}" ]; then
        "$FREEIPA_VM_SECRET_HOOK" store "$DEPLOYMENT" "$1" "$f" </dev/null \
            || warn "FREEIPA_VM_SECRET_HOOK failed for $1; the secret is still in $f"
    fi
}

secret() { cat "$SECRETS/$1"; }

ensure_dirs() {
    (umask 077 && mkdir -p "$WORK" "$SECRETS/ssh" "$WORK/ssh" "$LOGS" "$WORK/backups")
    chmod 700 "$WORK" "$SECRETS" "$SECRETS/ssh"
}

ensure_ssh_key() {
    [ -f "$SSH_KEY" ] && return 0
    ssh-keygen -q -t ed25519 -N '' -C "freeipa-vm:$DEPLOYMENT" -f "$SSH_KEY"
    chmod 600 "$SSH_KEY"
}

# logfile STEP: a new log file for one step.
logfile() { printf '%s/%s-%s.log' "$LOGS" "$(date -u +%Y%m%dT%H%M%SZ)" "$1"; }

# Address arithmetic for IPv4 /24s and the overlap check.
# shellcheck disable=SC2086  # split on dots
ip2int() { local IFS=.; set -- $1;
 printf '%u' $(( ($1 << 24) + ($2 << 16) + ($3 << 8) + $4 )); }
int2ip() { local n=$1; printf '%u.%u.%u.%u' $(( n >> 24 & 255 )) $(( n >> 16 & 255 )) $(( n >> 8 & 255 )) $(( n & 255 )); }
subnet_base() { printf '%s' "${1%/*}"; }
# host_ip SUBNET N: the Nth address of a /24 (N=1 is the gateway).
host_ip() { int2ip $(( $(ip2int "$(subnet_base "$1")") + $2 )); }
# overlaps A/LEN B/LEN: true if the two prefixes share an address.
overlaps() {
    local a=${1%/*} al=${1#*/} b=${2%/*} bl=${2#*/} l m
    [ "$al" = "$1" ] && al=32
    [ "$bl" = "$2" ] && bl=32
    l=$(( al < bl ? al : bl ))
    m=$(( l == 0 ? 0 : (0xFFFFFFFF << (32 - l)) & 0xFFFFFFFF ))
    [ $(( $(ip2int "$a") & m )) -eq $(( $(ip2int "$b") & m )) ]
}

valid_subnet24() { [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.0/24$ ]]; }
valid_ip() { [[ $1 =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; }
# in_subnet24 IP SUBNET: IP is a host address (.1-.254) of the /24 SUBNET.
in_subnet24() { valid_ip "$1" && overlaps "$1" "$2" && [ "${1##*.}" -ge 1 ] && [ "${1##*.}" -le 254 ]; }

# MAC addresses: lower case, colon-separated; new ones in the Incus/LXD prefix 00:16:3e.
valid_mac() { [[ $1 =~ ^[0-9a-f]{2}(:[0-9a-f]{2}){5}$ ]]; }
random_mac() { printf '00:16:3e:%s\n' "$(od -An -N3 -tx1 /dev/urandom | xargs | tr ' ' ':')"; }

# confirm PROMPT: true on y/yes from a terminal; false otherwise.
confirm() {
    local a
    [ -t 0 ] || return 1
    read -r -p "$1 [y/N] " a
    [[ $a =~ ^[Yy]([Ee][Ss])?$ ]]
}
