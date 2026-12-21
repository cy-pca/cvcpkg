#!/usr/bin/env bash
# recipes/odfpy-src/build.sh -- stage odfpy-cp311, odfpy-cp312, odfpy-cp313 and odfpy-cp313t's upstream source tree at src/odfpy-src/
# (a source package: see docs/source-recipes.md).  Hand-written in the form
# tools/make_source_package.py writes.
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
