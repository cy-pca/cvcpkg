#!/usr/bin/env bash
# recipes/whisper-cpp-cuda/build.sh — build whisper.cpp (and the ggml copy in
# its source tree) with the CPU backends and the CUDA backend, on Linux.
# Windows: build.ps1.  The configuration, shared with whisper-cpp, and why, is
# in recipes/_common/whisper-cpp.sh.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"
# shellcheck source=../_common/whisper-cpp.sh
source "${SCRIPT_DIR}/../_common/whisper-cpp.sh"

wcpp_build cuda
