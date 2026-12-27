#!/usr/bin/env bash
# recipes/laz-perf/build.sh — build laz-perf as a shared library.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

cvc_cmake_build \
    -DWITH_TESTS=OFF
