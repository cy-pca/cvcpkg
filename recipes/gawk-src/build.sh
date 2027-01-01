#!/usr/bin/env bash
# recipes/gawk-src/build.sh -- stage gawk's upstream source tree at src/gawk-src/
# (a source package: see docs/source-recipes.md).
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
