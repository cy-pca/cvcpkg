#!/usr/bin/env bash
# recipes/audio-cpp/test.sh — the programs and launchers are installed and run,
# and --list-devices shows the CPU.  The checks, shared with audio-cpp-cuda,
# are in recipes/_common/audio-cpp.sh; the audio-cpp-model-* tests synthesize
# speech.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../_common/audio-cpp.sh
source "${SCRIPT_DIR}/../_common/audio-cpp.sh"

acpp_test cpu
