#!/usr/bin/env bash
# recipes/whisper-cpp-cuda/test.sh — the programs run, the microphone programs
# find libSDL2, a CPU backend module loads from bin/ and, on a host with an
# NVIDIA GPU, so does the CUDA module.  The checks, shared with whisper-cpp,
# are in recipes/_common/whisper-cpp.sh.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../_common/whisper-cpp.sh
source "${SCRIPT_DIR}/../_common/whisper-cpp.sh"

wcpp_test cuda
