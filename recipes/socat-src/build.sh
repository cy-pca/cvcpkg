#!/usr/bin/env bash
# recipes/socat-src/build.sh -- stage socat's upstream source tree at src/socat-src/
# (a source package: see docs/source-recipes.md), in the layout
# tools/make_source_package.py writes.
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
