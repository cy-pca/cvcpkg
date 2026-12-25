# shellcheck shell=bash disable=SC2034  # sourced by the hooks
# freeipa-server-vm lifecycle hooks (cvcpkg lifecycle prototype, cy-pca/cvcpkg#698).
# cvcpkg passes the recipe's lifecycle params as CVC_PARAM_*; each hook maps them
# onto the same freeipa-vm commands the plain-script path uses, so the two paths
# build exactly the same thing.  The deployment's state (settings, secrets,
# backups) lives in the controller's FREEIPA_VM_HOME, as with the plain script;
# the marker on every Incus/LXD object names this cvcpkg prefix.
FREEIPA_VM="$CVC_PREFIX/bin/freeipa-vm"
DEPLOYMENT=${CVC_PARAM_DEPLOYMENT:?}
export FREEIPA_VM_OWNER="cvcpkg:${CVC_PACKAGE:?}:${CVC_PREFIX:?}"
[ -z "${CVC_PARAM_STATE_DIR:-}" ] || export FREEIPA_VM_HOME="$CVC_PARAM_STATE_DIR"
log() { printf '[freeipa-server-vm] %s\n' "$*" >&2; }
