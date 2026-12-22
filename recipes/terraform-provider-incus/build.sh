#!/usr/bin/env bash
# recipes/terraform-provider-incus/build.sh — stage the Incus provider as an
# OpenTofu filesystem mirror.
#
# Downloads the host's provider zip named in recipe.yaml, checks its sha256,
# and installs it unchanged in the "packed" mirror layout
# (<hostname>/<namespace>/<type>/terraform-provider-<type>_<ver>_<os>_<arch>.zip),
# so the hash tofu records is upstream's.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="1.2.1"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=recipes/_common/prebuilt-fetch.sh
source "${SCRIPT_DIR}/../_common/prebuilt-fetch.sh"

asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}/dl")"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}"
(cd "${X}" && unzip -q "${asset}")
[ -f "${X}/terraform-provider-incus_v${VER}" ] \
    || { echo "no terraform-provider-incus_v${VER} in $(basename "${asset}")" >&2; exit 1; }

MIRROR="${CVC_INSTALL_DIR}/share/opentofu/plugins/registry.opentofu.org/lxc/incus"
mkdir -p "${MIRROR}"
install -m 0644 "${asset}" "${MIRROR}/$(basename "${asset}")"

LIC="${CVC_INSTALL_DIR}/share/licenses/terraform-provider-incus"
DOC="${CVC_INSTALL_DIR}/share/doc/terraform-provider-incus"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${X}/LICENSE.md" "${LIC}/LICENSE.md"
cat > "${DOC}/SOURCE" <<EOF
terraform-provider-incus ${VER} is the project's release zip from
https://github.com/lxc/terraform-provider-incus/releases/tag/v${VER}
($(basename "${asset}"), sha256 $(cvc_prebuilt_sha256 "${asset}")), unchanged,
installed as an OpenTofu packed filesystem mirror under
share/opentofu/plugins/registry.opentofu.org/lxc/incus/.
It is licensed under the Mozilla Public License 2.0 (../../licenses/terraform-provider-incus/LICENSE.md).
Source: https://github.com/lxc/terraform-provider-incus/tree/v${VER}
EOF
