#!/usr/bin/env bash
# recipes/freeipa-server-vm/build.sh — stage freeipa-vm, its guest scripts and
# the lifecycle hooks.  Nothing is compiled and nothing outside the prefix is
# touched: VMs are created when an operator runs `freeipa-vm up` (or, with
# cvcpkg's lifecycle hooks, by the install hook).
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SHARE="${CVC_INSTALL_DIR}/share/freeipa-server-vm"
LIBEXEC="${CVC_INSTALL_DIR}/libexec/freeipa-server-vm"

mkdir -p "${CVC_INSTALL_DIR}/bin" "${SHARE}/lib" "${SHARE}/guest" "${SHARE}/systemd" "${LIBEXEC}" \
    "${CVC_INSTALL_DIR}/share/doc/freeipa-server-vm" "${CVC_INSTALL_DIR}/share/licenses/freeipa-server-vm"
install -m 0755 "${SCRIPT_DIR}/bin/freeipa-vm" "${CVC_INSTALL_DIR}/bin/freeipa-vm"
for f in common host guest commands policy; do
    install -m 0644 "${SCRIPT_DIR}/lib/${f}.sh" "${SHARE}/lib/${f}.sh"
done
mkdir -p "${SHARE}/policy/lookup_plugins" "${SHARE}/policy/example"
install -m 0644 "${SCRIPT_DIR}/policy/site.yml" "${SHARE}/policy/site.yml"
install -m 0644 "${SCRIPT_DIR}/policy/lookup_plugins/freeipa_vm_policy.py" \
    "${SHARE}/policy/lookup_plugins/freeipa_vm_policy.py"
for f in groups hostgroups hbac sudo; do
    install -m 0644 "${SCRIPT_DIR}/policy/example/${f}.yaml" "${SHARE}/policy/example/${f}.yaml"
done
for f in server-install replica-install client-install backup backup-schedule restore ldap-check; do
    install -m 0755 "${SCRIPT_DIR}/guest/${f}.sh" "${SHARE}/guest/${f}.sh"
done
install -m 0644 "${SCRIPT_DIR}/images.env" "${SHARE}/images.env"
install -m 0644 "${SCRIPT_DIR}/lifecycle/lifecycle.yaml" "${SHARE}/lifecycle.yaml"
install -m 0644 "${SCRIPT_DIR}"/systemd/freeipa-vm-pull-backups@.{service,timer} "${SHARE}/systemd/"
install -m 0644 "${SCRIPT_DIR}/lifecycle/common.sh" "${LIBEXEC}/common.sh"
for f in install plan uninstall; do
    install -m 0755 "${SCRIPT_DIR}/lifecycle/${f}.sh" "${LIBEXEC}/${f}.sh"
done
install -m 0644 "${SCRIPT_DIR}/README.md" "${CVC_INSTALL_DIR}/share/doc/freeipa-server-vm/README.md"
install -m 0644 "${SCRIPT_DIR}/LICENSE" "${CVC_INSTALL_DIR}/share/licenses/freeipa-server-vm/LICENSE"
