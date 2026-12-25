#!/usr/bin/env bash
# freeipa-server-vm install hook: record the deployment (first install only),
# then bring up the primary and any replicas.  Re-running converges.
set -euo pipefail
# shellcheck source=recipes/freeipa-server-vm/lifecycle/common.sh
. "$CVC_PREFIX/libexec/freeipa-server-vm/common.sh"
args=(--domain "${CVC_PARAM_DOMAIN:?}" --server "${CVC_PARAM_SERVER:-ipa1}"
      --dns "${CVC_PARAM_DNS:-yes}" --ca "${CVC_PARAM_CA:-yes}"
      --cpu "${CVC_PARAM_CPU:-2}" --memory "${CVC_PARAM_MEMORY:-4GiB}" --disk "${CVC_PARAM_DISK:-20GiB}")
for p in realm host cli project target pool subnet bridge network ip admin_email image image_arch nat isolate; do
    n="CVC_PARAM_$(printf '%s' "$p" | tr '[:lower:]' '[:upper:]')"
    [ -z "${!n:-}" ] || args+=("--${p//_/-}" "${!n}")
done
for f in ${CVC_PARAM_FORWARDERS:-}; do args+=(--forwarder "$f"); done
for a in ${CVC_PARAM_INGRESS_ALLOW:-}; do args+=(--ingress-allow "$a"); done
for b in ${CVC_PARAM_BIND_ACCOUNTS//,/ }; do args+=(--bind-account "$b"); done
if ! "$FREEIPA_VM" status "$DEPLOYMENT" >/dev/null 2>&1; then
    "$FREEIPA_VM" init "$DEPLOYMENT" "${args[@]}"
fi
"$FREEIPA_VM" up "$DEPLOYMENT"
for r in ${CVC_PARAM_REPLICAS//,/ }; do "$FREEIPA_VM" replica "$DEPLOYMENT" "$r"; done
"$FREEIPA_VM" verify "$DEPLOYMENT"
