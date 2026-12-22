#!/usr/bin/env bash
# recipes/node-exporter/build.sh — stage node_exporter's release binary.
#
# Downloads the host's archive named in recipe.yaml, checks its sha256, and
# installs bin/node_exporter unchanged with the licence, NOTICE and a SOURCE
# note.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="1.13.1"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=recipes/_common/prebuilt-fetch.sh
source "${SCRIPT_DIR}/../_common/prebuilt-fetch.sh"

asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}/dl")"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}" "${CVC_INSTALL_DIR}/bin"
tar xzf "${asset}" -C "${X}" --strip-components=1
[ -f "${X}/node_exporter" ] || { echo "no node_exporter in $(basename "${asset}")" >&2; exit 1; }
install -m 0755 "${X}/node_exporter" "${CVC_INSTALL_DIR}/bin/node_exporter"

LIC="${CVC_INSTALL_DIR}/share/licenses/node-exporter"
DOC="${CVC_INSTALL_DIR}/share/doc/node-exporter"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${X}/LICENSE" "${LIC}/LICENSE"
install -m 0644 "${X}/NOTICE" "${LIC}/NOTICE"
cat > "${DOC}/SOURCE" <<EOF
node_exporter ${VER} is the Prometheus project's release binary from
https://github.com/prometheus/node_exporter/releases/tag/v${VER}
($(basename "${asset}"), sha256 $(cvc_prebuilt_sha256 "${asset}")), unchanged.
It is licensed under the Apache License 2.0 (../../licenses/node-exporter/LICENSE, NOTICE).
Source: https://github.com/prometheus/node_exporter/tree/v${VER}
EOF

# First line only, without `| head -1`: under pipefail, head exiting early can
# kill the writer with SIGPIPE and fail the build (gnmic writes line by line).
out="$("${CVC_INSTALL_DIR}/bin/node_exporter" --version 2>&1)"
echo "${out%%$'\n'*}"
