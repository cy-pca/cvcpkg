#!/usr/bin/env bash
# recipes/audio-cpp/build.sh — build audio.cpp (and the ggml copy in its source
# tree, and eSpeak-ng linked in) with the CPU backends, and Metal on Apple
# silicon, on Linux and macOS.  Windows: build.ps1.  The configuration and
# layout, shared with audio-cpp-cuda, and why, are in
# recipes/_common/audio-cpp.sh.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"
# shellcheck source=../_common/audio-cpp.sh
source "${SCRIPT_DIR}/../_common/audio-cpp.sh"

ACPP_RECIPE_NAME=audio-cpp
acpp_build cpu
