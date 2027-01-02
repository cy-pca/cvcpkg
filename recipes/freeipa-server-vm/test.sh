#!/usr/bin/env bash
# recipes/freeipa-server-vm/test.sh — check the staged package without a host.
#
#  1. Every script parses (bash -n) and freeipa-vm starts from the prefix.
#  2. The address arithmetic (subnet overlap, host addresses) is right.
#  3. `init` records a deployment without touching any host (defaults: NAT only
#     while installing, the isolation ACL on; neither on an existing network): settings 0600,
#     directories 0700, no secret generated yet; bad input is refused; an
#     existing deployment is not overwritten.
#  4. `policy check` passes the example policy and refuses names under txwtf-
#     (and --protect prefixes), FreeIPA's built-ins, unknown kinds and keys and
#     duplicates, before any server is involved; a template in a policy value
#     stays text.
# Creating VMs needs an Incus/LXD host; the runbook (docs/freeipa.md) has the
# end-to-end tests.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
echo "-- freeipa-server-vm test --"
F="${CVC_INSTALL_DIR}/bin/freeipa-vm"
S="${CVC_INSTALL_DIR}/share/freeipa-server-vm"
[ -x "$F" ] || { echo "FAIL: $F missing or not executable"; exit 1; }
for f in "$F" "$S"/lib/*.sh "$S"/guest/*.sh "${CVC_INSTALL_DIR}"/libexec/freeipa-server-vm/*.sh; do
    bash -n "$f" || { echo "FAIL: $f does not parse"; exit 1; }
done
"$F" version | grep -q '^freeipa-vm ' || { echo "FAIL: version"; exit 1; }
"$F" help | grep -q 'restore-drill' || { echo "FAIL: help"; exit 1; }

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export FREEIPA_VM_HOME="$T/state"

# 2. arithmetic
(
    # shellcheck source=/dev/null
    . "$S/lib/common.sh"
    [ "$(host_ip 10.20.30.0/24 10)" = 10.20.30.10 ] || { echo "FAIL: host_ip"; exit 1; }
    overlaps 10.20.30.0/24 10.20.0.0/16 || { echo "FAIL: overlap /16"; exit 1; }
    overlaps 10.20.30.7/32 10.20.30.0/24 || { echo "FAIL: overlap /32"; exit 1; }
    ! overlaps 10.20.31.0/24 10.20.30.0/24 || { echo "FAIL: no overlap"; exit 1; }
    # shellcheck source=/dev/null
    . "$S/lib/host.sh"
    r=$(private_except 10.20.30.0/24)
    case ",$r," in *",10.20.30.0/24,"*) echo "FAIL: private_except kept the subnet"; exit 1 ;; esac
    case ",$r," in *",10.20.31.0/24,"*) ;; *) echo "FAIL: private_except lost a neighbour"; exit 1 ;; esac
    case ",$r," in *",192.168.0.0/16,"*) ;; *) echo "FAIL: private_except lost 192.168/16"; exit 1 ;; esac
)

# 3. init touches no host (--cli and --pool given, so nothing is detected)
"$F" init t1 --domain ipa.example.test --subnet 10.20.30.0/24 --cli incus --pool p1 2>/dev/null
D="$FREEIPA_VM_HOME/t1"
mode() { stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"; }
[ "$(mode "$D/deployment.env")" = 600 ] || { echo "FAIL: deployment.env mode"; exit 1; }
for d in "$D" "$D/secrets"; do
    [ "$(mode "$d")" = 700 ] || { echo "FAIL: $d mode"; exit 1; }
done
[ -z "$(ls -A "$D/secrets/ssh")" ] || { echo "FAIL: init generated secrets"; exit 1; }
grep -qx 'REALM=IPA.EXAMPLE.TEST' "$D/deployment.env" || { echo "FAIL: realm"; exit 1; }
grep -qx 'IP_ipa1=10.20.30.10' "$D/deployment.env" || { echo "FAIL: primary address"; exit 1; }
grep -qx 'DRILL_SUBNET=10.20.31.0/24' "$D/deployment.env" || { echo "FAIL: drill subnet"; exit 1; }
grep -qx 'FORWARDERS=10.20.30.1' "$D/deployment.env" || { echo "FAIL: forwarder"; exit 1; }
grep -qx 'NAT=install' "$D/deployment.env" || { echo "FAIL: NAT should default to install"; exit 1; }
grep -qx 'ISOLATE=yes' "$D/deployment.env" || { echo "FAIL: ISOLATE should default to yes"; exit 1; }
"$F" init t4 --domain ipa.example.test --network br0 --ip 192.0.2.10 --cli incus --pool p1 --bind-account app 2>/dev/null
grep -qx 'NAT=on' "$FREEIPA_VM_HOME/t4/deployment.env" || { echo "FAIL: NAT on an existing network"; exit 1; }
grep -qx 'BIND_ACCOUNTS=app' "$FREEIPA_VM_HOME/t4/deployment.env" || { echo "FAIL: bind account setting"; exit 1; }
if "$F" init t1 --domain ipa.example.test --subnet 10.20.30.0/24 --cli incus --pool p1 2>/dev/null; then
    echo "FAIL: init overwrote a deployment"; exit 1
fi
if "$F" init t2 --domain nodots --subnet 10.20.30.0/24 --cli incus --pool p1 2>/dev/null; then
    echo "FAIL: accepted a one-label domain"; exit 1
fi
if "$F" init t3 --domain ipa.example.test --subnet 10.20.30.0/16 --cli incus --pool p1 2>/dev/null; then
    echo "FAIL: accepted a /16"; exit 1
fi
if "$F" init BAD --domain ipa.example.test --subnet 10.20.30.0/24 --cli incus --pool p1 2>/dev/null; then
    echo "FAIL: accepted an upper-case deployment name"; exit 1
fi

# 3b. --parent: a host bridge we don't manage (static addresses from the seed,
#     an egress NIC by DHCP); nothing is created, nothing is filtered by an ACL.
"$F" init t5 --domain cypca.example.test --realm CYPCA.EXAMPLE.TEST --parent br-mgmt --subnet 10.30.0.0/24 \
    --ip 10.30.0.10 --mtu 1450 --egress macvlan:eno3 --mac 00:16:3e:aa:00:10 --egress-mac 00:16:3e:aa:01:10 \
    --target m0 --forwarder 10.30.0.16 --cli lxc --pool p1 2>/dev/null || { echo "FAIL: init --parent"; exit 1; }
E5="$FREEIPA_VM_HOME/t5/deployment.env"
for l in 'NIC_MODE=parent' 'BRIDGE=br-mgmt' 'BRIDGE_CREATE=no' 'MTU=1450' 'EGRESS=macvlan:eno3' 'REALM=CYPCA.EXAMPLE.TEST' \
         'IP_ipa1=10.30.0.10' 'MAC_ipa1=00:16:3e:aa:00:10' 'EGRESS_MAC_ipa1=00:16:3e:aa:01:10' 'ISOLATE=no' \
         'NAT=on' 'FORWARDERS=10.30.0.16' 'DRILL_SUBNET=10.30.1.0/24' 'TARGET=m0'; do
    grep -qx "$l" "$E5" || { echo "FAIL: --parent: no $l"; cat "$E5"; exit 1; }
done
refused_init() { # refused_init WHY ARGS...: init must refuse ARGS
    local why=$1; shift
    if "$F" init tx --domain cypca.example.test --cli lxc --pool p1 "$@" 2>/dev/null; then
        echo "FAIL: init accepted $why"; exit 1
    fi
    rm -rf "$FREEIPA_VM_HOME/tx"
}
refused_init "a single-label realm" --subnet 10.20.30.0/24 --realm CYPCA
refused_init "a lower-case realm" --subnet 10.20.30.0/24 --realm cypca.example.test
refused_init "--parent without --egress" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10
refused_init "--parent without --ip" --parent br-mgmt --subnet 10.30.0.0/24 --egress macvlan:eno3
refused_init "--parent with --ip outside --subnet" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.31.0.10 --egress macvlan:eno3
refused_init "--parent without --subnet" --parent br-mgmt --ip 10.30.0.10 --egress macvlan:eno3
refused_init "--parent with --network" --parent br-mgmt --network n1 --subnet 10.30.0.0/24 --ip 10.30.0.10 --egress macvlan:eno3
refused_init "--parent with --isolate yes" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10 --egress macvlan:eno3 --isolate yes
refused_init "--parent with --nat install" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10 --egress macvlan:eno3 --nat install
refused_init "a bad --egress" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10 --egress bridged:br0
refused_init "an upper-case --mac" --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10 --egress macvlan:eno3 --mac 00:16:3E:AA:00:10
refused_init "--egress without --parent" --subnet 10.20.30.0/24 --egress macvlan:eno3
# What a --parent VM is given: its seed's network config, and the drill's bridge name.
# shellcheck disable=SC2034  # DEPLOYMENT, BRIDGE and NIC_MODE are read by the sourced functions
(
    # shellcheck source=/dev/null
    . "$S/lib/common.sh"
    # shellcheck source=/dev/null
    . "$S/lib/host.sh"
    # shellcheck source=/dev/null
    . "$E5"
    DEPLOYMENT=t5
    n=$(network_config 00:16:3e:aa:00:10 10.30.0.10 00:16:3e:aa:01:10)
    printf '%s\n' "$n" | grep -q 'macaddress: "00:16:3e:aa:00:10"' || { echo "FAIL: network_config primary MAC"; exit 1; }
    printf '%s\n' "$n" | grep -q 'addresses: \[10.30.0.10/24\]' || { echo "FAIL: network_config address"; exit 1; }
    printf '%s\n' "$n" | grep -q 'mtu: 1450' || { echo "FAIL: network_config MTU"; exit 1; }
    [ "$(printf '%s\n' "$n" | grep -c 'dhcp4: true')" = 1 ] || { echo "FAIL: network_config: DHCP on the egress NIC only"; exit 1; }
    ! printf '%s\n' "$n" | grep -q 'gateway\|routes' || { echo "FAIL: network_config routes the primary"; exit 1; }
    [ "${n%%$'\n'*}" = "version: 2" ] || { echo "FAIL: network_config header"; exit 1; }
    [ "$(drill_bridge)" = fipa-t5d0 ] || { echo "FAIL: drill bridge on --parent: $(drill_bridge)"; exit 1; }
    BRIDGE=fipa-t1 NIC_MODE=bridge
    [ "$(drill_bridge)" = fipa-t1d0 ] || { echo "FAIL: drill bridge: $(drill_bridge)"; exit 1; }
    m=$(random_mac)
    valid_mac "$m" && [ "${m:0:9}" = 00:16:3e: ] || { echo "FAIL: random_mac $m"; exit 1; }
    # A generated MAC is recorded and visible in this shell (the install step reads it).
    set_paths t5
    ensure_mac vmx EGRESS_MAC
    valid_mac "$(setting EGRESS_MAC_vmx)" || { echo "FAIL: ensure_mac left EGRESS_MAC_vmx unset here"; exit 1; }
    grep -q '^EGRESS_MAC_vmx=' "$SETTINGS" || { echo "FAIL: ensure_mac did not record it"; exit 1; }
    ensure_mac ipa1 EGRESS_MAC
    [ "$(setting EGRESS_MAC_ipa1)" = 00:16:3e:aa:01:10 ] || { echo "FAIL: ensure_mac replaced a given MAC"; exit 1; }
    in_subnet24 10.30.0.254 10.30.0.0/24 && ! in_subnet24 10.30.0.0 10.30.0.0/24 && ! in_subnet24 10.30.1.5 10.30.0.0/24 \
        || { echo "FAIL: in_subnet24"; exit 1; }
)

# 4. policy: the example passes `policy check` with the packaged ansible-core
#    and ansible-freeipa (build dependencies); what policy must not do is
#    refused before any server is involved; policy values stay data.
command -v ansible-playbook >/dev/null 2>&1 \
    || { echo "FAIL: no ansible-playbook (ansible-core-cp312 is a build dependency)"; exit 1; }
FREEIPA_VM_ANSIBLE_BIN=$(dirname "$(command -v ansible-playbook)")
# PYTHONDONTWRITEBYTECODE: the builder packs this tree after the test, so the
# lookup plugin's __pycache__ must not be written into it.
export FREEIPA_VM_ANSIBLE_BIN HOME="$T/home" TMPDIR="$T" PYTHONDONTWRITEBYTECODE=1
mkdir -p "$HOME"
for loc in "${LC_ALL:-}" C.UTF-8 C.utf8 en_US.UTF-8; do   # ansible needs a UTF-8 locale
    [ -n "$loc" ] || continue
    if LC_ALL="$loc" ansible-playbook --version >/dev/null 2>&1; then export LC_ALL="$loc"; break; fi
done
"$F" policy check "$S/policy/example" 2>"$T/check.err" || { cat "$T/check.err"; echo "FAIL: example policy"; exit 1; }
grep -q 'groups 2, hostgroups 1, hbacrules 5, sudorules 1' "$T/check.err" \
    || { cat "$T/check.err"; echo "FAIL: example policy summary"; exit 1; }
# refused YAML MESSAGE [PROTECT]: the example plus x.yaml holding YAML is refused with MESSAGE.
refused() {
    rm -rf "$T/pol" && mkdir "$T/pol" && cp "$S"/policy/example/*.yaml "$T/pol/"
    printf '%s\n' "$1" >"$T/pol/x.yaml"
    if "$F" policy check "$T/pol" ${3:+--protect "$3"} >"$T/out" 2>&1; then
        echo "FAIL: accepted: $1"; exit 1
    fi
    grep -q -- "$2" "$T/out" || { cat "$T/out"; echo "FAIL: wrong refusal for: $1"; exit 1; }
}
refused 'groups: [{name: TXWTF-Ops}]' "protected prefix"
refused 'hostgroups: [{name: txwtf-machines, host: [a.example]}]' "protected prefix"
refused 'sudorules: [{name: lab-x, group: [ops]}]' "protected prefix" lab-
refused 'protected_prefixes: [lab-]
hbacrules: [{name: lab-x}]' "protected prefix"
refused 'groups: [{name: admins, user: [alice]}]' "built-in groups"
refused 'hbacrules: [{name: allow_all, group: [ops]}]' "built-in HBAC rule"
refused 'hbacsvcs: [{name: sshd, state: absent}]' "default HBAC services"
refused 'groups: [{name: OPS}]' "already defined in groups.yaml"
refused 'groups: [{name: x, users: [alice]}]' "unknown key"
refused 'policies: []' "unknown kind"
refused 'groups: [{name: x, user: alice}]' "list of names"
refused 'groups: [{name: x, state: absent, user: [a]}]' "absent object takes no other keys"
refused 'sudorules: [{name: x, enabled: "no"}]' "true or false"
# Members may name txwtf's objects: granting a group changes the rule, not the group.
rm -rf "$T/pol" && mkdir "$T/pol"
printf '%s\n' 'hbacrules: [{name: pushed, group: [txwtf-ops], hostgroup: [txwtf-machines], hbacsvc: [sshd]}]' \
    >"$T/pol/a.yaml"
"$F" policy check "$T/pol" 2>"$T/out" || { cat "$T/out"; echo "FAIL: members naming txwtf- objects"; exit 1; }
# A template in a policy file is data: rendering the value the way site.yml's
# tasks do gives the text back and runs nothing.
cat >"$T/pol/b.yaml" <<EOF
groups: [{name: t, description: "{{ lookup('pipe', 'touch $T/templated') }}"}]
EOF
cat >"$T/render.yml" <<'EOF'
- hosts: localhost
  gather_facts: false
  tasks:
    - ansible.builtin.set_fact: {p: "{{ query('freeipa_vm_policy', policy_dir)[0] }}"}
    - ansible.builtin.debug: {msg: "description={{ item.description }}"}
      loop: "{{ p.groups }}"
EOF
ANSIBLE_LOOKUP_PLUGINS="$S/policy/lookup_plugins" ansible-playbook -i localhost, -c local \
    -e policy_dir="$T/pol" "$T/render.yml" >"$T/out" 2>&1 || { cat "$T/out"; echo "FAIL: render"; exit 1; }
grep -q "description={{ lookup('pipe'" "$T/out" || { cat "$T/out"; echo "FAIL: value not kept as text"; exit 1; }
[ ! -e "$T/templated" ] || { echo "FAIL: a policy value was run as a template"; exit 1; }
if [ -n "$(find "${CVC_INSTALL_DIR}" -name __pycache__ -print)" ]; then
    echo "FAIL: the test left __pycache__ in the payload"; exit 1
fi
echo "PASS: freeipa-server-vm"
