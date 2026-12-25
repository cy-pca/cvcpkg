# shellcheck shell=bash disable=SC2153,SC2029  # settings from deployment.env; remote commands are built here on purpose
# freeipa-vm: reaching the VMs.  SSH is the one transport: it works the same
# for a VM on a local Incus bridge, one behind a remote host (that host becomes
# the jump host) and a machine that is not a VM of ours at all (`enroll`).
#
# Secrets never appear in a command line on the controller or the host, in an
# environment passed over SSH, in a cloud-init seed or in a log: a step that
# needs one gets it on stdin into /run/freeipa-vm/secrets.env in the VM (tmpfs,
# 0600), and the guest script deletes it as soon as it has read it.  (Inside the
# VM, ipa-server-install and friends take the passwords as arguments; they mask
# them in their logs.)

guest_ssh_opts() {
    printf '%s\n' -i "$SSH_KEY" -o BatchMode=yes -o IdentitiesOnly=yes \
        -o UserKnownHostsFile="$KNOWN_HOSTS" -o StrictHostKeyChecking=yes \
        -o ConnectTimeout=20 -o ServerAliveInterval=30 -o LogLevel=ERROR
    if [ -n "$HOST" ]; then printf '%s\n' -J "$HOST"; fi
}

# guest_ssh NAME [COMMAND...]: ssh root@ the VM NAME of this deployment.
guest_ssh() {
    local name=$1 ip
    shift
    ip=$(vm_ip "$name")
    [ -n "$ip" ] || die "no VM $name in deployment $DEPLOYMENT"
    local -a o=()
    local l
    while IFS= read -r l; do o+=("$l"); done < <(guest_ssh_opts)
    ssh "${o[@]}" "root@$ip" "$@"
}

# target_ssh TARGET [COMMAND...]: TARGET is a VM name, or ssh:[user@]host for a
# machine reached with the operator's own SSH setup (it must allow sudo).
target_ssh() {
    local t=$1
    shift
    if [[ $t == ssh:* ]]; then
        # FREEIPA_VM_TARGET_SSH_OPTS: extra ssh options for such machines (-i, -J, -o ...).
        local -a extra=()
        read -r -a extra <<<"${FREEIPA_VM_TARGET_SSH_OPTS:-}"
        ssh ${extra[@]+"${extra[@]}"} -o BatchMode=yes -o ConnectTimeout=20 "${t#ssh:}" sudo "$@"
    else
        guest_ssh "$t" "$@"
    fi
}

# send_secrets TARGET: stdin -> /run/freeipa-vm/secrets.env on TARGET.
send_secrets() {
    target_ssh "$1" bash -c "'umask 077 && mkdir -p /run/freeipa-vm && cat > /run/freeipa-vm/secrets.env'"
}

# guest_run TARGET SCRIPT [KEY=VALUE...]: run guest/SCRIPT on TARGET as root with
# those settings exported, its output shown and kept in logs/.
guest_run() {
    local t=$1 script=$2 lf kv rc=0
    shift 2
    lf=$(logfile "${t#ssh:}-${script%.sh}")
    log "running $script on ${t#ssh:} (log: $lf)"
    {
        for kv in "$@"; do printf 'export %q\n' "$kv"; done
        cat "$FREEIPA_VM_SHARE/guest/$script"
    } | target_ssh "$t" bash -s 2>&1 | tee "$lf" >&2 || rc=$?
    [ "$rc" -eq 0 ] || log "$script on ${t#ssh:} failed (exit $rc); see $lf"
    return "$rc"
}

# admin_run [NAME]: run a bash script (stdin) on server NAME (default the
# primary) with a Kerberos ticket for admin.  The password goes first on stdin
# and never into a command line.  Output goes to stdout, not to logs/: callers
# use it for values (one-time passwords) that must not be logged.
admin_run() {
    local name=${1:-$SERVER}
    {
        secret admin.password
        printf '\n'
        cat
    } | guest_ssh "$name" bash -c "'IFS= read -r P; export KRB5CCNAME=FILE:/run/freeipa-vm-admin.\$\$; printf %s \"\$P\" | kinit admin >/dev/null || exit 1; unset P; bash -s; rc=\$?; kdestroy >/dev/null 2>&1; exit \$rc'"
}

# wait_ssh NAME: wait until NAME answers SSH and cloud-init has finished.
wait_ssh() {
    local _
    for _ in $(seq 1 60); do
        guest_ssh "$1" true 2>/dev/null && break
        sleep 5
    done
    guest_ssh "$1" 'cloud-init status --wait >/dev/null 2>&1 || true'
}
