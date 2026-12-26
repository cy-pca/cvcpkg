# shellcheck shell=bash disable=SC2153  # settings come from deployment.env
# freeipa-vm: policy as code.  A policy directory (YAML: user groups, host
# groups, HBAC and sudo rules, their members) is applied to a deployment with
# ansible-freeipa, from this controller.  See docs/freeipa.md, "Policy as code".
#
# The admin password never reaches Ansible: freeipa-vm runs kinit on the server
# with the password on SSH stdin (as `admin` does), into a ticket cache in
# /run/freeipa-vm that lives for the run (and at most an hour), and the
# playbook's modules use that ticket.  Names under txwtf- (and any --protect
# prefix) are refused before anything reaches the server.

# policy_tools: find ansible-playbook (ANSIBLE_BIN) and the collection.
policy_tools() {
    local bin=""
    if [ -n "${FREEIPA_VM_ANSIBLE_BIN:-}" ]; then
        bin=$FREEIPA_VM_ANSIBLE_BIN
    elif [ -x "$FREEIPA_VM_SHARE/../../bin/ansible-playbook" ]; then
        bin=$(cd "$FREEIPA_VM_SHARE/../../bin" && pwd)
    elif command -v ansible-playbook >/dev/null 2>&1; then
        bin=$(dirname "$(command -v ansible-playbook)")
    fi
    [ -x "${bin:-/nonexistent}/ansible-playbook" ] \
        || die "policy needs ansible-core and ansible-freeipa on this controller: cvcpkg install ansible-core-cp312 ansible-freeipa (into this prefix, or put that prefix's bin/ on PATH, or set FREEIPA_VM_ANSIBLE_BIN to it)"
    ANSIBLE_BIN=$bin
    # A cvcpkg prefix keeps collections in share/ansible/collections; use only
    # those, so a different copy in ~/.ansible cannot stand in for the pinned one.
    POLICY_COLLECTIONS=""
    if [ -d "$bin/../share/ansible/collections/ansible_collections/freeipa/ansible_freeipa" ]; then
        POLICY_COLLECTIONS=$(cd "$bin/../share/ansible/collections" && pwd)
    fi
}

# json_str S: S as a JSON string.
json_str() {
    local s=${1//\\/\\\\}
    s=${s//\"/\\\"}
    printf '"%s"' "$s"
}

# policy_files RUN MODE: inventory, ansible.cfg and extra vars for one run in RUN.
# The controller is in the inventory by name, so `--limit localhost` (the
# check run) matches it once the server is in there too; `check` has no
# deployment, so no server.
policy_files() {
    local run=$1 mode=$2 ip jump="" p first=1
    {
        printf '{"all": {"hosts": {"localhost": {"ansible_connection": "local"}}}'
        if [ "$mode" != check ]; then
            ip=$(vm_ip "$POLICY_ON")
            [ -n "$ip" ] || die "no VM $POLICY_ON in deployment $DEPLOYMENT"
            [ -z "$HOST" ] || jump=" -o ProxyJump=$HOST"
            printf ', '
            policy_inventory "$ip" "$jump"
        fi
        printf '}\n'
    } >"$run/inventory.json"
    {
        printf '{"policy_dir": %s, "policy_ccache": %s, "policy_protect": [' \
            "$(json_str "$POLICY_DIR")" "$(json_str "$POLICY_CCACHE")"
        for p in ${POLICY_PROTECT[@]+"${POLICY_PROTECT[@]}"}; do
            [ "$first" = 1 ] || printf ', '
            first=0
            json_str "$p"
        done
        printf ']}\n'
    } >"$run/vars.json"
    {
        printf '[defaults]\n'
        printf 'inventory = %s\n' "$run/inventory.json"
        printf 'home = %s\n' "$POLICY_HOME"
        printf 'local_tmp = %s\n' "$run/tmp"
        printf 'lookup_plugins = %s\n' "$FREEIPA_VM_SHARE/policy/lookup_plugins"
        [ -z "$POLICY_COLLECTIONS" ] || printf 'collections_path = %s\ncollections_scan_sys_path = False\n' "$POLICY_COLLECTIONS"
        printf 'host_key_checking = True\nretry_files_enabled = False\n'
        printf 'display_skipped_hosts = False\ndisplay_ok_hosts = False\n'
        printf 'interpreter_python = /usr/bin/python3\n'
        [ "$mode" = check ] || printf 'log_path = %s\n' "$(logfile "policy-$mode")"
        printf '[ssh_connection]\npipelining = True\ncontrol_path_dir = %s\n' "$POLICY_HOME/cp"
    } >"$run/ansible.cfg"
}

# policy_inventory IP JUMP: the "ipaserver" group, a member of the inventory's
# JSON object: the server as Ansible reaches it, with the deployment's key,
# pinned host keys and jump host (as guest_ssh does).
policy_inventory() {
    printf '"ipaserver": {"hosts": {%s: {"ansible_host": %s}}, "vars": {' \
        "$(json_str "$POLICY_ON")" "$(json_str "$1")"
    printf '"ansible_user": "root", "ansible_python_interpreter": "/usr/bin/python3", '
    printf '"ansible_ssh_private_key_file": %s, ' "$(json_str "$SSH_KEY")"
    printf '"ansible_ssh_common_args": %s}}' "$(json_str "-o IdentitiesOnly=yes -o UserKnownHostsFile=$KNOWN_HOSTS -o StrictHostKeyChecking=yes -o ConnectTimeout=20 -o ServerAliveInterval=30$2")"
}

# policy_kinit: a ticket for admin on $POLICY_ON in $POLICY_CCACHE (1 hour at most).
policy_kinit() {
    {
        secret admin.password
        printf '\n'
    } | guest_ssh "$POLICY_ON" bash -c "'umask 077 && mkdir -p /run/freeipa-vm && IFS= read -r P && printf %s \"\$P\" | KRB5CCNAME=$POLICY_CCACHE kinit -l 1h admin >/dev/null; rc=\$?; unset P; exit \$rc'" \
        || die "kinit as admin on $POLICY_ON failed"
}

policy_kdestroy() {
    guest_ssh "$POLICY_ON" "kdestroy -c $POLICY_CCACHE >/dev/null 2>&1; rm -f ${POLICY_CCACHE#FILE:}" || true
}

# policy_playbook RUN [ARGS...]: ansible-playbook policy/site.yml with RUN's config.
# No bytecode: Python would write __pycache__ into the prefix's collection
# (which `ansible-galaxy collection verify` then reports as modified) and next
# to the lookup plugin.
policy_playbook() {
    local run=$1
    shift
    PATH="$ANSIBLE_BIN:$PATH" ANSIBLE_CONFIG="$run/ansible.cfg" PYTHONDONTWRITEBYTECODE=1 \
        "$ANSIBLE_BIN/ansible-playbook" -e "@$run/vars.json" "$@" "$FREEIPA_VM_SHARE/policy/site.yml" </dev/null
}

cmd_policy() {
    local usage="usage: freeipa-vm policy plan|apply DEPLOYMENT DIR [--on NAME] [--protect PREFIX]... | policy check DIR [--protect PREFIX]..."
    local mode=${1:-}
    case "$mode" in
        check) [ $# -ge 2 ] || die "$usage"; POLICY_DIR=$2; shift 2; POLICY_ON="" ;;
        plan|apply) [ $# -ge 3 ] || die "$usage"; load_deployment "$2"; POLICY_DIR=$3; shift 3; POLICY_ON=$SERVER ;;
        *) die "$usage" ;;
    esac
    POLICY_PROTECT=()
    while [ $# -gt 0 ]; do
        case "$1" in
            --on) [ "$mode" != check ] || die "policy check takes no --on"; POLICY_ON=$2 ;;
            --protect) POLICY_PROTECT+=("$2") ;;
            *) die "policy: unknown option $1" ;;
        esac
        shift 2
    done
    [ -d "$POLICY_DIR" ] || die "policy: $POLICY_DIR is not a directory"
    POLICY_DIR=$(cd "$POLICY_DIR" && pwd)
    policy_tools
    local suffix run rc=0 out="" changed
    suffix=$(LC_ALL=C tr -dc 'a-z0-9' < <(head -c 512 /dev/urandom) | cut -c1-12)
    POLICY_CCACHE="FILE:/run/freeipa-vm/policy-$suffix.ccache"
    if [ "$mode" = check ]; then
        run=$(mktemp -d "${TMPDIR:-/tmp}/freeipa-vm-policy.XXXXXX")
        POLICY_HOME="$run/ansible"
    else
        run=$(mktemp -d "$WORK/policy.XXXXXX")
        POLICY_HOME="$WORK/ansible"
    fi
    (umask 077 && mkdir -p "$run/tmp" "$POLICY_HOME/cp")
    policy_files "$run" "$mode"
    POLICY_RUN=$run   # the EXIT trap runs after this function's locals are gone
    trap 'rm -rf "$POLICY_RUN"' EXIT
    # The policy is read and checked on this controller first, with no host in
    # play; nothing reaches the server unless that passes.
    ANSIBLE_DISPLAY_OK_HOSTS=true policy_playbook "$run" --limit localhost >"$run/check.out" 2>&1 \
        || { cat "$run/check.out" >&2; die "policy: $POLICY_DIR was refused (nothing was sent to any server)"; }
    sed -n 's/^ *"msg": "\(.*\)"$/\1/p' "$run/check.out" | sed 's/^/[freeipa-vm] policy: /' >&2
    if [ "$mode" = check ]; then
        log "policy check: $POLICY_DIR is valid"
        return 0
    fi
    log "policy $mode: $POLICY_DIR against $POLICY_ON.$DOMAIN"
    policy_kinit
    trap 'policy_kdestroy; rm -rf "$POLICY_RUN"' EXIT
    out="$run/out"
    if [ "$mode" = plan ]; then
        policy_playbook "$run" --check --diff | tee "$out" || rc=$?
    else
        policy_playbook "$run" | tee "$out" || rc=$?
    fi
    [ "$rc" -eq 0 ] || die "policy $mode failed (exit $rc)"
    # One "changed: [host] => (item=NAME)" line per object changed (every policy
    # task loops over objects); the recap's changed= counts tasks.
    [ -n "$(sed -n "s/^${POLICY_ON}[[:space:]]*:.*changed=\([0-9][0-9]*\).*/\1/p" "$out")" ] \
        || die "policy $mode: no result for $POLICY_ON in ansible's recap"
    changed=$(grep -c '^changed: \[' "$out" || true)
    case "$mode:$changed" in
        plan:0) log "policy plan: no changes" ;;
        plan:*) log "policy plan: $changed change(s) to make (nothing was changed; run policy apply)" ;;
        apply:0) log "policy apply: no changes; the domain already matches $POLICY_DIR" ;;
        apply:*) log "policy apply: $changed change(s) made" ;;
    esac
}
