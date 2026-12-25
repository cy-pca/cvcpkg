#!/usr/bin/env bash
# freeipa-server-vm uninstall hook: cvcpkg has shown the plan and had the
# user's yes (or --yes).  Deletes only objects carrying this install's marker;
# keeps the state directory (secrets and backups) unless the purge param is yes.
set -euo pipefail
# shellcheck source=recipes/freeipa-server-vm/lifecycle/common.sh
. "$CVC_PREFIX/libexec/freeipa-server-vm/common.sh"
"$FREEIPA_VM" status "$DEPLOYMENT" >/dev/null 2>&1 || { log "no deployment $DEPLOYMENT; nothing to do"; exit 0; }
extra=()
[ "${CVC_PARAM_PURGE:-no}" != yes ] || extra+=(--purge)
"$FREEIPA_VM" down "$DEPLOYMENT" --yes ${extra[@]+"${extra[@]}"}
