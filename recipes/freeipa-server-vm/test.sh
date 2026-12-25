#!/usr/bin/env bash
# recipes/freeipa-server-vm/test.sh — check the staged package without a host.
#
#  1. Every script parses (bash -n) and freeipa-vm starts from the prefix.
#  2. The address arithmetic (subnet overlap, host addresses) is right.
#  3. `init` records a deployment without touching any host (defaults: NAT only
#     while installing, the isolation ACL on; neither on an existing network): settings 0600,
#     directories 0700, no secret generated yet; bad input is refused; an
#     existing deployment is not overwritten.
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
echo "PASS: freeipa-server-vm"
