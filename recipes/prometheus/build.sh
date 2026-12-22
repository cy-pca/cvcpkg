#!/usr/bin/env bash
# recipes/prometheus/build.sh — stage Prometheus's release binaries.
#
# Downloads the host's archive named in recipe.yaml, checks its sha256, and
# installs bin/prometheus and bin/promtool unchanged, with upstream's example
# configuration, the licence, NOTICE and a SOURCE note.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="3.17.0"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=recipes/_common/prebuilt-fetch.sh
source "${SCRIPT_DIR}/../_common/prebuilt-fetch.sh"

asset="$(cvc_prebuilt_fetch "${CVC_BUILD_DIR}/dl")"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}" "${CVC_INSTALL_DIR}/bin"
tar xzf "${asset}" -C "${X}" --strip-components=1
for tool in prometheus promtool; do
    [ -f "${X}/${tool}" ] || { echo "no ${tool} in $(basename "${asset}")" >&2; exit 1; }
    install -m 0755 "${X}/${tool}" "${CVC_INSTALL_DIR}/bin/${tool}"
done

mkdir -p "${CVC_INSTALL_DIR}/share/prometheus"
install -m 0644 "${X}/prometheus.yml" "${CVC_INSTALL_DIR}/share/prometheus/prometheus.yml"

LIC="${CVC_INSTALL_DIR}/share/licenses/prometheus"
DOC="${CVC_INSTALL_DIR}/share/doc/prometheus"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${X}/LICENSE" "${LIC}/LICENSE"
install -m 0644 "${X}/NOTICE" "${LIC}/NOTICE"
cat > "${DOC}/SOURCE" <<EOF
Prometheus ${VER} (prometheus, promtool) is the project's release from
https://github.com/prometheus/prometheus/releases/tag/v${VER}
($(basename "${asset}"), sha256 $(cvc_prebuilt_sha256 "${asset}")), unchanged.
It is licensed under the Apache License 2.0 (../../licenses/prometheus/LICENSE, NOTICE).
Source: https://github.com/prometheus/prometheus/tree/v${VER}
EOF

# First line only, without `| head -1`: under pipefail, head exiting early can
# kill the writer with SIGPIPE and fail the build (gnmic writes line by line).
for tool in prometheus promtool; do
    out="$("${CVC_INSTALL_DIR}/bin/${tool}" --version 2>&1)"
    echo "${out%%$'\n'*}"
done
