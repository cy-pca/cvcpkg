# shellcheck shell=bash
# recipes/_common/whisper-cpp.sh — the build and the test shared by
# recipes/whisper-cpp (CPU) and recipes/whisper-cpp-cuda (CPU + CUDA).  The
# Windows build is whisper-cpp.ps1 beside this file; the test runs under Git
# Bash there too.
#
#   source "${SCRIPT_DIR}/../_common/whisper-cpp.sh"
#   wcpp_build [cpu|cuda]      # from build.sh, after env-${CVC_PLATFORM}.sh
#   wcpp_test  [cpu|cuda]      # from test.sh
#
# Portability: the shared build (the default, CVC_LINK=shared) turns on
# GGML_BACKEND_DL + GGML_CPU_ALL_VARIANTS.  ggml then builds one CPU backend
# module per instruction-set level and, at run time, loads the best one the
# CPU supports.  Without that, GGML_NATIVE=OFF alone still compiles the single
# CPU backend for AVX2/FMA/F16C/BMI2 on x86_64, which dies with SIGILL on an
# older CPU.  The modules install to bin/, beside the programs, which is where
# ggml_backend_load_all() looks (see the recipes' notes for library users).
# The CUDA backend is one more such module (bin/libggml-cuda.so,
# bin/ggml-cuda.dll), loaded only when the driver and a GPU are there.
#
# GGML_BACKEND_DL needs shared libraries, so the static build links one CPU
# backend with every optional instruction set off (x86_64: SSE4.2 only).
#
# GGML_OPENMP=OFF: ggml then uses its own thread pool.  With OpenMP on, the
# libraries would need the compiler's libgomp/libomp at run time, which
# neither the bundle nor a minimal system has.
#
# WHISPER_SDL2=ON builds the microphone programs whisper-stream,
# whisper-command and whisper-lsp against the sdl2 package.  talk-llama is
# patched out (no-talk-llama.patch): it fetches llama.cpp from GitHub at
# configure time.

_wcpp_die() { echo "whisper-cpp: $*" >&2; exit 1; }

wcpp_build() {
    local variant="${1:-cpu}"
    : "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
    : "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

    local args=(
        -DWHISPER_BUILD_TESTS=OFF
        -DWHISPER_BUILD_EXAMPLES=ON
        -DWHISPER_BUILD_SERVER=ON
        -DWHISPER_SDL2=ON
        -DWHISPER_CURL=OFF
        -DWHISPER_FATAL_WARNINGS=OFF
        -DGGML_NATIVE=OFF
        -DGGML_OPENMP=OFF
        -DGGML_CCACHE=OFF
        -DGGML_BUILD_TESTS=OFF
        -DGGML_BUILD_EXAMPLES=OFF
    )

    if [[ "${CVC_LINK:-shared}" == "static" ]]; then
        [[ "${variant}" == "cuda" ]] && _wcpp_die "the CUDA build needs CVC_LINK=shared (GGML_BACKEND_DL)"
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

    case "${variant}" in
        cpu) ;;
        cuda)
            # The cuda-toolkit and cuda-cublas build dependencies lay the
            # toolkit out under <prefix>/cuda.  Name it explicitly so a system
            # toolkit on the builder is never picked up instead.  A fleet job
            # or `cvcpkg install` puts both in the deps prefix; `cvcpkg build
            # --with-deps` puts cuda-toolkit (build-only) in the build prefix
            # and cuda-cublas (also a runtime dep) in the deps prefix.
            : "${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set}"
            local cuda="" cublas_inc="" root
            for root in "${CVC_DEPS_PREFIX}" "${CVC_BUILD_PREFIX:-}"; do
                [ -n "${root}" ] || continue
                [ -z "${cuda}" ] && [ -x "${root}/cuda/bin/nvcc" ] && cuda="${root}/cuda"
                [ -z "${cublas_inc}" ] && [ -f "${root}/cuda/include/cublas_v2.h" ] && cublas_inc="${root}/cuda/include"
            done
            [ -n "${cuda}" ] || _wcpp_die "no cuda/bin/nvcc in ${CVC_DEPS_PREFIX} or ${CVC_BUILD_PREFIX:-the build prefix} (cuda-toolkit build dependency)"
            [ -n "${cublas_inc}" ] || _wcpp_die "no cuda/include/cublas_v2.h in ${CVC_DEPS_PREFIX} or ${CVC_BUILD_PREFIX:-the build prefix} (cuda-cublas build dependency)"
            # The architecture list is ggml's own default for CUDA 12.9
            # (CMAKE_CUDA_ARCHITECTURES unset, GGML_NATIVE=OFF): PTX for
            # 50/61/70/75/80/90, SASS for 86, 89, 120a and 121a.
            args+=(
                -DGGML_CUDA=ON
                -DGGML_CUDA_NCCL=OFF
                -DCUDAToolkit_ROOT="${cuda}"
                -DCMAKE_CUDA_COMPILER="${cuda}/bin/nvcc"
            )
            # cuda-cublas puts its Linux libraries in <prefix>/lib, not beside
            # the toolkit's in cuda/lib64, so name them for FindCUDAToolkit.
            # When it sits in another prefix than the toolkit, its headers are
            # not under CUDAToolkit_INCLUDE_DIRS either.
            local lib cublas_root="${cublas_inc%/cuda/include}"
            for lib in cublas cublasLt; do
                [ -e "${cublas_root}/lib/lib${lib}.so" ] \
                    || _wcpp_die "no lib/lib${lib}.so in ${cublas_root} (cuda-cublas build dependency)"
                args+=("-DCUDA_${lib}_LIBRARY=${cublas_root}/lib/lib${lib}.so")
            done
            if [ "${cublas_inc}" != "${cuda}/include" ]; then
                args+=("-DCMAKE_CUDA_FLAGS=-I${cublas_inc}")
            fi
            ;;
        *) _wcpp_die "unknown variant '${variant}'" ;;
    esac

    cvc_cmake_build "${args[@]}"

    # Upstream's test recording, for smoke tests and the model packages' tests.
    mkdir -p "${CVC_INSTALL_DIR}/share/whisper-cpp/samples"
    cp "${CVC_SOURCE_DIR}/samples/jfk.wav" "${CVC_INSTALL_DIR}/share/whisper-cpp/samples/jfk.wav"
}

# Check the installed programs run and, in the shared build, that ggml finds
# and loads a CPU backend module from bin/ (and, for the CUDA build on a host
# with an NVIDIA GPU, the CUDA module).
#
# No model ships with this package, so nothing is transcribed here; each
# whisper-cpp-model-* package's test transcribes share/whisper-cpp/samples/
# jfk.wav with its model.  `whisper-bench -w 1` (a memcpy benchmark, a few
# seconds, no model) loads the ggml backends first (ggml_backend_load_all())
# and logs "load_backend: loaded CPU backend from <path>".  In the shared build
# the test needs that line: a missing or unloadable module would otherwise go
# unnoticed until a user runs a model.  (whisper-cli is no use for this: it
# checks the model file exists before it loads any backend.)  The microphone
# programs are run with --help, which exits before SDL opens a device but
# after the loader has resolved libSDL2.
wcpp_test() {
    local variant="${1:-cpu}"
    : "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
    local P="${CVC_INSTALL_DIR}"
    local name="whisper-cpp"
    [[ "${variant}" == "cuda" ]] && name="whisper-cpp-cuda"

    _wcpp_fail() { echo "FAIL: $*"; exit 1; }
    _wcpp_prog() {
        local x
        for x in "${P}/bin/$1" "${P}/bin/$1.exe"; do
            if [ -f "${x}" ] && [ -x "${x}" ]; then
                echo "${x}"
                return 0
            fi
        done
        return 1
    }

    echo "-- ${name} test --"

    local p
    for p in whisper-cli whisper-server whisper-bench whisper-quantize \
             whisper-vad-speech-segments parakeet-cli parakeet-quantize \
             whisper-stream whisper-command whisper-lsp; do
        _wcpp_prog "${p}" >/dev/null || _wcpp_fail "bin/${p} not installed"
    done
    [ -f "${P}/share/whisper-cpp/samples/jfk.wav" ] || _wcpp_fail "share/whisper-cpp/samples/jfk.wav not installed"
    echo "  OK: programs and sample installed"

    # The deps prefix holds libSDL2 (and, for CUDA, cuBLAS) when the test runs
    # in the build; an installed prefix holds both in its own bin/ and lib/.
    local d path_add="${P}/bin" lib_add="${P}/lib"
    for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
        [ -n "${d}" ] || continue
        path_add="${path_add}:${d}/bin"
        lib_add="${lib_add}:${d}/lib"
    done
    export PATH="${path_add}:${PATH}"
    export LD_LIBRARY_PATH="${lib_add}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
    export DYLD_FALLBACK_LIBRARY_PATH="${lib_add}${DYLD_FALLBACK_LIBRARY_PATH:+:${DYLD_FALLBACK_LIBRARY_PATH}}"

    "$(_wcpp_prog whisper-cli)" --help > /dev/null 2>&1 || _wcpp_fail "whisper-cli --help exited non-zero"
    echo "  OK: whisper-cli --help"
    for p in whisper-stream whisper-command whisper-lsp; do
        "$(_wcpp_prog "${p}")" --help > /dev/null 2>&1 || _wcpp_fail "${p} --help exited non-zero (libSDL2 not found?)"
    done
    echo "  OK: whisper-stream, whisper-command, whisper-lsp --help"

    local out
    out="$(mktemp)"
    # shellcheck disable=SC2064
    trap "rm -f '${out}'" EXIT
    "$(_wcpp_prog whisper-bench)" -w 1 -t 1 > "${out}" 2>&1 || { cat "${out}"; _wcpp_fail "whisper-bench -w 1 exited non-zero"; }
    echo "  OK: whisper-bench -w 1"

    # The shared build installs the modules as bin/libggml-cpu-<level>.so/.dylib
    # (bin/ggml-cpu-<level>.dll on Windows); the static build has none.
    local modules loaded
    modules="$(find "${P}/bin" -maxdepth 1 -name '*ggml-cpu-*' | wc -l | tr -d ' ')"
    if [ "${modules}" -eq 0 ]; then
        echo "  OK: no CPU backend modules (static build), nothing to load"
    else
        echo "  ${modules} CPU backend modules in bin/"
        loaded="$(grep -E 'loaded CPU backend from' "${out}" || true)"
        if [ -z "${loaded}" ]; then
            cat "${out}"
            _wcpp_fail "whisper-bench loaded no CPU backend module from bin/"
        fi
        echo "  OK: ${loaded}"
    fi

    if [[ "${variant}" == "cuda" ]]; then
        [ -n "$(find "${P}/bin" -maxdepth 1 \( -name 'libggml-cuda.so' -o -name 'ggml-cuda.dll' \))" ] \
            || _wcpp_fail "bin/ has no CUDA backend module (libggml-cuda.so / ggml-cuda.dll)"
        echo "  OK: CUDA backend module installed"
        # Loading it needs the NVIDIA driver (libcuda / nvcuda.dll); a builder
        # without a GPU cannot, and ggml then runs on the CPU.  With a GPU the
        # module must load.
        local smi=""
        if command -v nvidia-smi >/dev/null 2>&1; then
            smi="nvidia-smi"
        elif [ -n "${SYSTEMROOT:-}" ] && [ -x "$(cygpath -u "${SYSTEMROOT}" 2>/dev/null)/System32/nvidia-smi.exe" ]; then
            smi="$(cygpath -u "${SYSTEMROOT}")/System32/nvidia-smi.exe"
        fi
        if [ -n "${smi}" ] && "${smi}" -L 2>/dev/null | grep -q '^GPU '; then
            loaded="$(grep -E 'loaded CUDA backend from' "${out}" || true)"
            if [ -z "${loaded}" ]; then
                cat "${out}"
                _wcpp_fail "this host has an NVIDIA GPU, but whisper-bench did not load the CUDA backend"
            fi
            echo "  OK: ${loaded}"
        else
            echo "  SKIP: no NVIDIA GPU here (nvidia-smi -L), so the CUDA module is not loaded"
        fi
    fi

    echo "-- ${name} test passed --"
}
