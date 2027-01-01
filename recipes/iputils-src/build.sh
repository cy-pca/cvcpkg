#!/usr/bin/env bash
# recipes/iputils-src/build.sh -- stage iputils's upstream source tree at
# src/iputils-src/ (a source package: see docs/source-recipes.md).  The whole
# release tarball is kept, including the man pages it ships pre-generated in
# doc/, which the iputils recipe installs without running xsltproc.
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
