#!/usr/bin/env bash
# recipes/gnmic/build.sh — stage gnmic's release binary.
#
# Downloads the host's archive named in recipe.yaml, checks its sha256, and
# installs bin/gnmic unchanged with the licence and a SOURCE note.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="0.50.0"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=recipes/_common/prebuilt-fetch.sh
source "${SCRIPT_DIR}/../_common/prebuilt-fetch.sh"

asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}/dl")"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}" "${CVC_INSTALL_DIR}/bin"
tar xzf "${asset}" -C "${X}"
[ -f "${X}/gnmic" ] || { echo "no gnmic in $(basename "${asset}")" >&2; exit 1; }
install -m 0755 "${X}/gnmic" "${CVC_INSTALL_DIR}/bin/gnmic"

LIC="${CVC_INSTALL_DIR}/share/licenses/gnmic"
DOC="${CVC_INSTALL_DIR}/share/doc/gnmic"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${X}/LICENSE" "${LIC}/LICENSE"
cat > "${DOC}/SOURCE" <<EOF
gnmic ${VER} is the OpenConfig project's release binary from
https://github.com/openconfig/gnmic/releases/tag/v${VER}
($(basename "${asset}"), sha256 $(cvc_prebuilt_sha256 "${asset}")), unchanged.
It is licensed under the Apache License 2.0 (../../licenses/gnmic/LICENSE).
Source: https://github.com/openconfig/gnmic/tree/v${VER}
EOF

# First line only, without `| head -1`: under pipefail, head exiting early can
# kill the writer with SIGPIPE and fail the build (gnmic writes line by line).
out="$("${CVC_INSTALL_DIR}/bin/gnmic" version)"
echo "${out%%$'\n'*}"
