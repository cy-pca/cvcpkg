#!/usr/bin/env bash
# recipes/audio-cpp-cuda/test.sh — as audio-cpp's test, plus the CUDA backend
# module is installed and, on a host with an NVIDIA GPU, --list-devices shows
# it.  The checks are in recipes/_common/audio-cpp.sh.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../_common/audio-cpp.sh
source "${SCRIPT_DIR}/../_common/audio-cpp.sh"

acpp_test cuda
