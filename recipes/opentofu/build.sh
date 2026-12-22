#!/usr/bin/env bash
# recipes/opentofu/build.sh — stage OpenTofu's release binary.
#
# Downloads the host's tofu archive named in recipe.yaml, checks its sha256,
# and installs bin/tofu unchanged with the licence and a SOURCE note.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="1.13.12"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=recipes/_common/prebuilt-fetch.sh
source "${SCRIPT_DIR}/../_common/prebuilt-fetch.sh"

asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}/dl")"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}" "${CVC_INSTALL_DIR}/bin"
tar xzf "${asset}" -C "${X}"
[ -f "${X}/tofu" ] || { echo "no tofu in $(basename "${asset}")" >&2; exit 1; }
install -m 0755 "${X}/tofu" "${CVC_INSTALL_DIR}/bin/tofu"

LIC="${CVC_INSTALL_DIR}/share/licenses/opentofu"
DOC="${CVC_INSTALL_DIR}/share/doc/opentofu"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${X}/LICENSE" "${LIC}/LICENSE"
cat > "${DOC}/SOURCE" <<EOF
OpenTofu ${VER} is the project's release binary from
https://github.com/opentofu/opentofu/releases/tag/v${VER}
($(basename "${asset}"), sha256 $(cvc_prebuilt_sha256 "${asset}")), unchanged.
It is licensed under the Mozilla Public License 2.0 (../../licenses/opentofu/LICENSE).
Source: https://github.com/opentofu/opentofu/tree/v${VER}
EOF

"${CVC_INSTALL_DIR}/bin/tofu" version
