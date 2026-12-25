#!/usr/bin/env bash
# freeipa-server-vm plan hook: what uninstall would destroy.  Read-only.
set -euo pipefail
# shellcheck source=recipes/freeipa-server-vm/lifecycle/common.sh
. "$CVC_PREFIX/libexec/freeipa-server-vm/common.sh"
if "$FREEIPA_VM" status "$DEPLOYMENT" >/dev/null 2>&1; then
    "$FREEIPA_VM" plan "$DEPLOYMENT"
else
    echo "No deployment $DEPLOYMENT was recorded; nothing outside the prefix to remove."
fi
