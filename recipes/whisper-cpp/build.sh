#!/usr/bin/env bash
# recipes/whisper-cpp/build.sh — build whisper.cpp (and the ggml copy in its
# source tree) on Linux, macOS and the BSDs.  Windows: build.ps1.
#
# Portability: the shared build (the default, CVC_LINK=shared) turns on
# GGML_BACKEND_DL + GGML_CPU_ALL_VARIANTS.  ggml then builds one CPU backend
# module per instruction-set level and, at run time, loads the best one the
# CPU supports.  Without that, GGML_NATIVE=OFF alone still compiles the single
# CPU backend for AVX2/FMA/F16C/BMI2 on x86_64, which dies with SIGILL on an
# older CPU.  The modules install to bin/, beside the programs, which is where
# ggml_backend_load_all() looks (see the recipe's notes for library users).
#
# GGML_BACKEND_DL needs shared libraries, so the static build links one CPU
# backend with every optional instruction set off (x86_64: SSE4.2 only).
#
# GGML_OPENMP=OFF: ggml then uses its own thread pool.  With OpenMP on, the
# libraries would need the compiler's libgomp/libomp at run time, which
# neither the bundle nor a minimal system has.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

args=(
    -DWHISPER_BUILD_TESTS=OFF
    -DWHISPER_BUILD_EXAMPLES=ON
    -DWHISPER_BUILD_SERVER=ON
    -DWHISPER_SDL2=OFF
    -DWHISPER_CURL=OFF
    -DWHISPER_FATAL_WARNINGS=OFF
    -DGGML_NATIVE=OFF
    -DGGML_OPENMP=OFF
    -DGGML_CCACHE=OFF
    -DGGML_BUILD_TESTS=OFF
    -DGGML_BUILD_EXAMPLES=OFF
)

if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    args+=(
        -DGGML_BACKEND_DL=OFF
        -DGGML_CPU_ALL_VARIANTS=OFF
        -DGGML_AVX=OFF -DGGML_AVX2=OFF -DGGML_AVX_VNNI=OFF
        -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF
        -DGGML_AVX512=OFF
    )
else
    args+=(
        -DGGML_BACKEND_DL=ON
        -DGGML_CPU_ALL_VARIANTS=ON
    )
fi

cvc_cmake_build "${args[@]}"

# Upstream's test recording, for smoke tests and the model packages' tests.
mkdir -p "${CVC_INSTALL_DIR}/share/whisper-cpp/samples"
cp "${CVC_SOURCE_DIR}/samples/jfk.wav" "${CVC_INSTALL_DIR}/share/whisper-cpp/samples/jfk.wav"
