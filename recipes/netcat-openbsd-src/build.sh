#!/usr/bin/env bash
# recipes/netcat-openbsd-src/build.sh -- stage netcat-openbsd's upstream source tree at
# src/netcat-openbsd-src/ (a source package: see docs/source-recipes.md).
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
