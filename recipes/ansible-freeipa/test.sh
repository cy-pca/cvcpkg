#!/usr/bin/env bash
# recipes/ansible-freeipa/test.sh — load the collection with ansible-core.
#
#  1. ansible-galaxy lists freeipa.ansible_freeipa 1.18.0 from this package's
#     collections directory.
#  2. ansible-doc loads the policy modules' documentation, and lists the
#     collection's modules.
#  3. A playbook using ipagroup, ipahostgroup, ipahbacrule and ipasudorule
#     passes `ansible-playbook --syntax-check`, which resolves every module
#     name; a misspelt module is refused.
#  4. Last, `collection verify --offline` checks every installed file against
#     the collection's own FILES.json, so it also catches anything the steps
#     above left in the payload.  The builder packs this tree after the test,
#     and Python would write plugins/doc_fragments/__pycache__/ into it when
#     ansible-doc imports a doc fragment; PYTHONDONTWRITEBYTECODE keeps it out
#     (+cvc.1 shipped it, and verify called it modified content).
#  Nothing contacts Galaxy or an IPA server.  The search path is this
#  package's directory only (sys.path scanning off), so a collection in the
#  build machine's ~/.ansible cannot stand in for it.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="1.18.0"
COLL="freeipa.ansible_freeipa"

echo "-- ansible-freeipa smoke test --"

for t in ansible ansible-galaxy ansible-doc ansible-playbook; do
    command -v "${t}" >/dev/null 2>&1 \
        || { echo "FAIL: no ${t} on PATH (ansible-core-cp312 is a build dependency)"; exit 1; }
done

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
export HOME="${T}/home" ANSIBLE_HOME="${T}/home/.ansible" ANSIBLE_LOCAL_TEMP="${T}/tmp"
mkdir -p "${HOME}" "${ANSIBLE_LOCAL_TEMP}"
export ANSIBLE_COLLECTIONS_PATH="${CVC_INSTALL_DIR}/share/ansible/collections"
export ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false ANSIBLE_NOCOLOR=1 ANSIBLE_FORCE_COLOR=0
export PYTHONDONTWRITEBYTECODE=1   # nothing written into the payload (see 4.)

# ansible-core refuses to start unless the locale's encoding is UTF-8.
for loc in "${LC_ALL:-}" C.UTF-8 C.utf8 en_US.UTF-8; do
    [ -n "${loc}" ] || continue
    if LC_ALL="${loc}" ansible --version >/dev/null 2>&1; then export LC_ALL="${loc}"; break; fi
done
ansible --version | head -1

# 1. Listed.
list="$(ansible-galaxy collection list "${COLL}" 2>&1)" || { echo "${list}"; echo "FAIL: collection list"; exit 1; }
echo "${list}"
echo "${list}" | grep -Eq "^${COLL}[[:space:]]+${EXPECT_VER}[[:space:]]*$" \
    || { echo "FAIL: ${COLL} ${EXPECT_VER} not listed"; exit 1; }

# 2. Documentation loads.
for m in ipauser ipagroup ipahost ipahostgroup ipahbacrule ipahbacsvc ipasudorule ipasudocmd; do
    ansible-doc -t module "${COLL}.${m}" > "${T}/doc.out" 2>&1 \
        || { cat "${T}/doc.out"; echo "FAIL: ansible-doc ${COLL}.${m}"; exit 1; }
done
n="$(ansible-doc -t module -l "${COLL}" 2>/dev/null | grep -c "^${COLL}\.")"
echo "ansible-doc lists ${n} modules in ${COLL}"
[ "${n}" -ge 40 ] || { echo "FAIL: expected at least 40 modules, found ${n}"; exit 1; }

# 3. Module names resolve in a playbook.
cat > "${T}/inventory.ini" <<'EOF'
[ipaserver]
ipa1.example.internal
EOF
cat > "${T}/policy.yml" <<'EOF'
- name: Policy
  hosts: ipaserver
  gather_facts: false
  module_defaults:
    group/freeipa.ansible_freeipa.modules:
      ipaadmin_principal: admin
      ipaadmin_password: "{{ ipaadmin_password }}"
  tasks:
    - name: User group
      freeipa.ansible_freeipa.ipagroup:
        name: ops
    - name: Host group
      freeipa.ansible_freeipa.ipahostgroup:
        name: web
    - name: HBAC rule
      freeipa.ansible_freeipa.ipahbacrule:
        name: ops-ssh-web
        group: [ops]
        hostgroup: [web]
        hbacsvc: [sshd]
    - name: Sudo rule
      freeipa.ansible_freeipa.ipasudorule:
        name: ops-all-web
        group: [ops]
        hostgroup: [web]
        cmdcategory: all
EOF
ansible-playbook -i "${T}/inventory.ini" --syntax-check "${T}/policy.yml"
sed 's/freeipa.ansible_freeipa.ipahbacrule:/freeipa.ansible_freeipa.ipahbacrulez:/' \
    "${T}/policy.yml" > "${T}/bad.yml"
if ansible-playbook -i "${T}/inventory.ini" --syntax-check "${T}/bad.yml" > "${T}/bad.out" 2>&1; then
    cat "${T}/bad.out"; echo "FAIL: a misspelt module passed --syntax-check"; exit 1
fi
grep -q "ipahbacrulez" "${T}/bad.out" || { cat "${T}/bad.out"; echo "FAIL: unexpected error"; exit 1; }
echo "misspelt module refused"

# 4. The payload is exactly the collection: verified last, after everything above ran.
ansible-galaxy collection verify --offline "${COLL}" >"${T}/verify.out" 2>&1 || true
tail -1 "${T}/verify.out"
grep -q "Successfully verified that checksums for '${COLL}:${EXPECT_VER}'" "${T}/verify.out" \
    || { cat "${T}/verify.out"; echo "FAIL: collection verify --offline"; exit 1; }

echo "PASS: ansible-freeipa ${EXPECT_VER}"
