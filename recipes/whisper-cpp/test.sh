#!/usr/bin/env bash
# recipes/whisper-cpp/test.sh — the programs run, the microphone programs find
# libSDL2, and the shared build loads a CPU backend module from bin/.  The
# checks, shared with whisper-cpp-cuda, are in recipes/_common/whisper-cpp.sh.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../_common/whisper-cpp.sh
source "${SCRIPT_DIR}/../_common/whisper-cpp.sh"

wcpp_test cpu
