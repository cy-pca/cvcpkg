#!/usr/bin/env bash
# recipes/gnmic/test.sh — smoke test the staged gnmic.
#
#  1. `gnmic version` reports the pinned release.
#  2. `gnmic path` generates the gNMI paths of a small YANG module.
#  3. A capabilities request to a closed local port fails with gnmic's own
#     connection error (the gRPC client runs), not a crash.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="0.50.0"

echo "-- gnmic smoke test (${CVC_PLATFORM:-native}) --"

G="${CVC_INSTALL_DIR}/bin/gnmic"
[ -x "${G}" ] || { echo "FAIL: ${G} missing or not executable"; exit 1; }
v="$("${G}" version)"
v="${v%%$'\n'*}"   # first line; no `| head -1` under pipefail (SIGPIPE)
echo "  ${v}"
case "${v}" in
    *"version : ${EXPECT_VER}") ;;
    *) echo "FAIL: expected gnmic ${EXPECT_VER}"; exit 1 ;;
esac

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
export HOME="${T}"

cat > "${T}/lab.yang" <<'EOF'
module lab {
  yang-version 1.1;
  namespace "urn:example:lab";
  prefix lab;
  container interfaces {
    list interface {
      key "name";
      leaf name { type string; }
      leaf mtu { type uint16; }
      container state {
        config false;
        leaf oper-status { type enumeration { enum up; enum down; } }
      }
    }
  }
}
EOF
paths="$("${G}" path --file "${T}/lab.yang" | sort)"
want='/interfaces/interface[name=*]/mtu
/interfaces/interface[name=*]/name
/interfaces/interface[name=*]/state/oper-status'
[ "${paths}" = "${want}" ] || { echo "${paths}"; echo "FAIL: unexpected paths from lab.yang"; exit 1; }
echo "  OK: gnmic path generated 3 paths from a YANG module"

if out="$("${G}" -a 127.0.0.1:1 --insecure --timeout 2s capabilities 2>&1)"; then
    echo "FAIL: capabilities against a closed port succeeded"; exit 1
fi
case "${out}" in
    # gnmic's own summary line, whatever the dial error was (refused, timeout).
    *"one or more requests failed"*) echo "  OK: capabilities to a closed port fails cleanly" ;;
    *) echo "${out}"; echo "FAIL: unexpected capabilities error"; exit 1 ;;
esac

echo "-- gnmic smoke test passed --"
