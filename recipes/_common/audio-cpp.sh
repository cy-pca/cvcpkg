# shellcheck shell=bash
# recipes/_common/audio-cpp.sh — the build and the test shared by
# recipes/audio-cpp (CPU, Metal on Apple silicon) and recipes/audio-cpp-cuda
# (CPU + CUDA).  The Windows build is audio-cpp.ps1 beside this file; the
# test runs under Git Bash there too.
#
#   source "${SCRIPT_DIR}/../_common/audio-cpp.sh"
#   acpp_build [cpu|cuda]      # from build.sh, after env-${CVC_PLATFORM}.sh
#   acpp_test  [cpu|cuda]      # from test.sh
#
# Layout.  audio.cpp has no install rules and builds its own copy of ggml
# (external/ggml, a different version from whisper.cpp's), so everything it
# runs goes into one private directory, <prefix>/libexec/audio-cpp: the
# programs audiocpp_cli, audiocpp_server and audiocpp_gguf, the ggml shared
# libraries and backend modules, and espeak-ng-data.bin.  bin/ holds only
# launchers (symlinks here, .cmd shims on Windows), so a prefix can hold
# whisper-cpp too without the two ggml builds overwriting each other.  ggml
# looks for its backend modules beside the program (it resolves the symlink),
# and the static eSpeak finds its data there as well.
#
# Linux: ENGINE_ENABLE_CPU_ALL_VARIANTS builds ggml shared, with one CPU
# backend module per instruction-set level, and loads the best one the CPU
# supports at run time (upstream's "portable" release build).  RPATH $ORIGIN.
# macOS: everything static, as upstream's release does (ggml's
# CPU_ALL_VARIANTS has no macOS module set); Metal on arm64.
#
# eSpeak-ng: AUDIOCPP_STATIC_ESPEAK links eSpeak-ng 1.52.0 into the programs
# and packs its data into espeak-ng-data.bin beside them.  Kokoro (English,
# Spanish, French, Hindi, Italian, Portuguese), Kitten, Piper and a few other
# frontends phonemize with it; without it they need a system libespeak-ng.
# eSpeak-ng is GPL-3.0-or-later, so the programs are too, as a whole.
# audio.cpp's CMake fetches the tarball with ExternalProject (URL + SHA-256);
# acpp_build downloads it first, to the place ExternalProject looks, and
# checks the same SHA-256, so the build itself makes no network request.
#
# Not built: the native model manager (AUDIOCPP_BUILD_NATIVE_MODEL_MANAGER,
# downloads from Hugging Face through a bundled BoringSSL; the models come
# from cvcpkg's audio-cpp-model-* packages), the C API library, Vulkan.
# ENGINE_ENABLE_OPENMP/GGML_OPENMP=OFF: ggml's own thread pool, so nothing
# needs the compiler's libgomp/libomp at run time (as in whisper-cpp).

ACPP_ESPEAK_URL="https://codeload.github.com/espeak-ng/espeak-ng/tar.gz/refs/tags/1.52.0"
ACPP_ESPEAK_SHA256="bb4338102ff3b49a81423da8a1a158b420124b055b60fa76cfb4b18677130a23"
ACPP_PROGRAMS=(audiocpp_cli audiocpp_server audiocpp_gguf)

_acpp_die() { echo "audio-cpp: $*" >&2; exit 1; }

_acpp_sha256() {
    local h
    if command -v sha256sum >/dev/null 2>&1; then
        h="$(sha256sum < "$1" | awk '{print $1}')"
    else
        h="$(shasum -a 256 < "$1" | awk '{print $1}')"
    fi
    echo "${h#\\}"
}

# The version from recipe.yaml (upstream_version), for --version.
_acpp_version() {
    awk '{ sub(/\r$/, "") } /^ *upstream_version:/ { v = $2; gsub(/"/, "", v); print v; exit }' \
        "$1/recipe.yaml"
}

# Download eSpeak-ng's source where audio.cpp's ExternalProject would put it
# (cmake/espeak_static.cmake: <build>/_deps/espeak-static/download).  With
# the file there and its hash matching URL_HASH, ExternalProject skips the
# download.
_acpp_prefetch_espeak() {
    local dir="${CVC_BUILD_DIR}/_deps/espeak-static/download"
    local file="${dir}/espeak-ng-1.52.0.tar.gz"
    mkdir -p "${dir}"
    if [ ! -f "${file}" ] || [ "$(_acpp_sha256 "${file}")" != "${ACPP_ESPEAK_SHA256}" ]; then
        echo "audio-cpp: downloading ${ACPP_ESPEAK_URL}"
        curl -fL --retry 5 --retry-delay 10 --retry-all-errors --connect-timeout 30 \
            -o "${file}.part" "${ACPP_ESPEAK_URL}"
        mv -f "${file}.part" "${file}"
    fi
    local actual
    actual="$(_acpp_sha256 "${file}")"
    [ "${actual}" = "${ACPP_ESPEAK_SHA256}" ] \
        || _acpp_die "espeak-ng-1.52.0.tar.gz: SHA-256 mismatch: expected ${ACPP_ESPEAK_SHA256}, got ${actual}"
}

acpp_build() {
    local variant="${1:-cpu}"
    : "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
    : "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"
    : "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
    local rdir version
    rdir="$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)"
    version="$(_acpp_version "${rdir}")"

    _acpp_prefetch_espeak

    # Always Release: eSpeak's ExternalProject builds Release whatever the
    # parent's configuration (the recipe is build_type_independent).
    local args=(
        -G Ninja
        -S "${CVC_SOURCE_DIR}"
        -B "${CVC_BUILD_DIR}"
        -DCMAKE_BUILD_TYPE=Release
        -DCMAKE_POLICY_VERSION_MINIMUM=3.5
        -DAUDIOCPP_VERSION="${version}"
        -DAUDIOCPP_DEPLOYMENT_BUILD=ON
        -DAUDIOCPP_BUILD_NATIVE_MODEL_MANAGER=OFF
        -DAUDIOCPP_BUILD_C_API=OFF
        -DAUDIOCPP_STATIC_ESPEAK=ON
        -DENGINE_BUILD_TESTS=OFF
        -DENGINE_ENABLE_NATIVE_CPU=OFF
        -DENGINE_ENABLE_OPENMP=OFF
        -DGGML_OPENMP=OFF
        -DGGML_CCACHE=OFF
        -DENGINE_ENABLE_VULKAN=OFF
        -DENGINE_ENABLE_LLAMAFILE=ON
    )
    case "${CVC_PLATFORM}" in
        linux)
            args+=(-DENGINE_ENABLE_CPU_ALL_VARIANTS=ON -DENGINE_ENABLE_METAL=OFF)
            ;;
        macos)
            local metal=OFF
            [ "${CVC_ARCH:-$(uname -m)}" = "arm64" ] || [ "${CVC_ARCH:-}" = "aarch64" ] && metal=ON
            args+=(
                -DENGINE_ENABLE_CPU_ALL_VARIANTS=OFF
                -DENGINE_ENABLE_METAL="${metal}"
                -DCMAKE_OSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET}"
            )
            ;;
        *) _acpp_die "unsupported platform '${CVC_PLATFORM}' (audio.cpp supports Linux, macOS and Windows)" ;;
    esac

    case "${variant}" in
        cpu) args+=(-DENGINE_ENABLE_CUDA=OFF) ;;
        cuda)
            [ "${CVC_PLATFORM}" = "linux" ] || _acpp_die "the CUDA build is for Linux and Windows"
            # cuda-toolkit, cuda-cublas and cuda-cufft (build dependencies) lay
            # the toolkit out under <prefix>/cuda, the Linux libraries in
            # <prefix>/lib; see recipes/_common/whisper-cpp.sh.
            : "${CVC_DEPS_PREFIX:?CVC_DEPS_PREFIX must be set}"
            local cuda="" cublas_inc="" cufft_inc="" root
            for root in "${CVC_DEPS_PREFIX}" "${CVC_BUILD_PREFIX:-}"; do
                [ -n "${root}" ] || continue
                [ -z "${cuda}" ] && [ -x "${root}/cuda/bin/nvcc" ] && cuda="${root}/cuda"
                [ -z "${cublas_inc}" ] && [ -f "${root}/cuda/include/cublas_v2.h" ] && cublas_inc="${root}/cuda/include"
                [ -z "${cufft_inc}" ] && [ -f "${root}/cuda/include/cufft.h" ] && cufft_inc="${root}/cuda/include"
            done
            [ -n "${cuda}" ] || _acpp_die "no cuda/bin/nvcc in ${CVC_DEPS_PREFIX} or ${CVC_BUILD_PREFIX:-the build prefix} (cuda-toolkit build dependency)"
            [ -n "${cublas_inc}" ] || _acpp_die "no cuda/include/cublas_v2.h in ${CVC_DEPS_PREFIX} or ${CVC_BUILD_PREFIX:-the build prefix} (cuda-cublas build dependency)"
            [ -n "${cufft_inc}" ] || _acpp_die "no cuda/include/cufft.h in ${CVC_DEPS_PREFIX} or ${CVC_BUILD_PREFIX:-the build prefix} (cuda-cufft build dependency)"
            args+=(
                -DENGINE_ENABLE_CUDA=ON
                -DENGINE_ENABLE_CUDA_GRAPHS=ON
                -DGGML_CUDA_NCCL=OFF
                -DCUDAToolkit_ROOT="${cuda}"
                -DCMAKE_CUDA_COMPILER="${cuda}/bin/nvcc"
            )
            local lib inc lib_root cuda_flags=""
            for lib in cublas cublasLt cufft; do
                case "${lib}" in cufft) inc="${cufft_inc}" ;; *) inc="${cublas_inc}" ;; esac
                lib_root="${inc%/cuda/include}"
                [ -e "${lib_root}/lib/lib${lib}.so" ] \
                    || _acpp_die "no lib/lib${lib}.so in ${lib_root} (cuda-cublas / cuda-cufft build dependency)"
                args+=("-DCUDA_${lib}_LIBRARY=${lib_root}/lib/lib${lib}.so")
            done
            for inc in "${cublas_inc}" "${cufft_inc}"; do
                if [ "${inc}" != "${cuda}/include" ] && [[ " ${cuda_flags} " != *" -I${inc} "* ]]; then
                    cuda_flags="${cuda_flags:+${cuda_flags} }-I${inc}"
                fi
            done
            [ -z "${cuda_flags}" ] || args+=("-DCMAKE_CUDA_FLAGS=${cuda_flags}")
            ;;
        *) _acpp_die "unknown variant '${variant}'" ;;
    esac

    cmake "${args[@]}"
    # Only the programs (upstream's release targets); the default target
    # would also build every demo and probe.  ggml's backend modules and the
    # eSpeak data are dependencies of these.
    if ! cmake --build "${CVC_BUILD_DIR}" -j "${CVC_JOBS:-4}" --target "${ACPP_PROGRAMS[@]}" \
            > "${CVC_BUILD_DIR}/build.log" 2>&1; then
        tail -n 150 "${CVC_BUILD_DIR}/build.log"
        echo "---- error lines ----"
        grep -E 'error|Error|FAILED' "${CVC_BUILD_DIR}/build.log" | tail -n 40
        _acpp_die "build failed (full log: ${CVC_BUILD_DIR}/build.log)"
    fi
    tail -n 5 "${CVC_BUILD_DIR}/build.log"

    acpp_stage
}

# Copy the programs, ggml's libraries and the eSpeak data from the build's
# bin/ to libexec/audio-cpp, and point bin/ at them.
acpp_stage() {
    local src="${CVC_BUILD_DIR}/bin"
    local dest="${CVC_INSTALL_DIR}/libexec/audio-cpp"
    mkdir -p "${dest}" "${CVC_INSTALL_DIR}/bin"
    local p f
    for p in "${ACPP_PROGRAMS[@]}"; do
        [ -f "${src}/${p}" ] || _acpp_die "${src}/${p} was not built"
        cp -p "${src}/${p}" "${dest}/"
        ln -sfn "../libexec/audio-cpp/${p}" "${CVC_INSTALL_DIR}/bin/${p}"
    done
    [ -f "${src}/espeak-ng-data.bin" ] || _acpp_die "${src}/espeak-ng-data.bin was not built"
    cp -p "${src}/espeak-ng-data.bin" "${dest}/"
    shopt -s nullglob
    for f in "${src}"/*.so "${src}"/*.so.* "${src}"/*.dylib; do
        cp -P "${f}" "${dest}/"
    done
    shopt -u nullglob

    # Licences: audio.cpp's (Apache-2.0); eSpeak-ng's, which covers the
    # programs as a whole (GPL-3.0-or-later); and the bundled third-party
    # code's.  cvcpkg adds the source tree's LICENSE itself.
    acpp_licenses "${CVC_SOURCE_DIR}" "${src}" "${CVC_INSTALL_DIR}/share/licenses/${ACPP_RECIPE_NAME:-audio-cpp}"

    # LibriSpeech test-clean 6930-75918-0000 (CC BY 4.0, from audio.cpp's
    # ASR fixtures): the reference voice the voice-cloning models' tests use.
    local samples="${CVC_INSTALL_DIR}/share/audio-cpp/samples"
    mkdir -p "${samples}"
    cp "${CVC_SOURCE_DIR}/assets/asr_validation/librispeech/librispeech_test_clean_6930-75918-0000.wav" "${samples}/"
    cp "${CVC_SOURCE_DIR}/assets/asr_validation/librispeech/librispeech_test_clean_6930-75918-0000.txt" "${samples}/"
    cat > "${samples}/README" <<'EOF'
librispeech_test_clean_6930-75918-0000.wav (16 kHz mono) and .txt (its
transcript): utterance 6930-75918-0000 of LibriSpeech test-clean (OpenSLR
SLR12, https://www.openslr.org/12), by Vassil Panayotov, Guoguo Chen, Daniel
Povey and Sanjeev Khudanpur, from LibriVox recordings.  Licence: Creative
Commons Attribution 4.0 International
(https://creativecommons.org/licenses/by/4.0/).  Copied unchanged from
audio.cpp's ASR validation assets (assets/asr_validation/librispeech).
The audio-cpp-model-* tests use it as the reference voice for voice cloning.
EOF
}

# acpp_licenses <source dir> <build bin dir> <licence dir>
acpp_licenses() {
    local src="$1" bin="$2" lic="$3"
    mkdir -p "${lic}/third-party"
    cp "${src}/LICENSE" "${lic}/LICENSE"
    if [ -f "${bin}/licenses/espeak-ng/COPYING" ]; then
        cp "${bin}/licenses/espeak-ng/COPYING" "${lic}/third-party/espeak-ng-COPYING"
    else
        _acpp_die "${bin}/licenses/espeak-ng/COPYING missing (static eSpeak-ng not staged?)"
    fi
    local d f
    for d in ggml cJSON cpp-httplib libyaml llama_tokenizer lz4 sentencepiece utf8proc; do
        for f in LICENSE LICENSE.md LICENSE.txt License.md COPYING; do
            if [ -f "${src}/external/${d}/${f}" ]; then
                cp "${src}/external/${d}/${f}" "${lic}/third-party/${d}-${f}"
                break
            fi
        done
    done
    cat > "${lic}/README" <<'EOF'
audio.cpp (https://github.com/0xShug0/audio.cpp) is Apache-2.0 (LICENSE).

The programs in libexec/audio-cpp link eSpeak-ng 1.52.0 statically
(https://github.com/espeak-ng/espeak-ng), which is GPL-3.0-or-later
(third-party/espeak-ng-COPYING); the programs are therefore distributed under
GPL-3.0-or-later as a whole.  espeak-ng-data.bin is eSpeak-ng's data, under
the same licence.  The corresponding source is audio.cpp's and eSpeak-ng's
release tarballs named in cvcpkg's audio-cpp recipe, with the recipe's
patches.

Also built in, each under its own licence (third-party/): ggml (MIT), cJSON
(MIT), cpp-httplib (MIT), libyaml (MIT), lz4 (BSD-2-Clause), sentencepiece
(Apache-2.0), utf8proc (MIT).  external/llama_tokenizer (unicode.cpp,
unicode-data.cpp, bpe-core.cpp) is tokenizer code from llama.cpp and carries
no licence file of its own; llama.cpp is MIT, by the ggml authors, the same
terms as third-party/ggml-LICENSE.
EOF
}

# Check the installed programs run, that the CPU backend (and, for the CUDA
# build on a host with an NVIDIA GPU, the CUDA backend) shows up in
# --list-devices, and that the eSpeak data is there.  No model ships with this
# package; each audio-cpp-model-* package's test synthesizes speech with its
# model.
acpp_test() {
    local variant="${1:-cpu}"
    : "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
    local P="${CVC_INSTALL_DIR}" name="audio-cpp" x p
    [[ "${variant}" == "cuda" ]] && name="audio-cpp-cuda"
    _acpp_fail() { echo "FAIL: $*"; exit 1; }
    echo "-- ${name} test --"

    for p in "${ACPP_PROGRAMS[@]}"; do
        x="${P}/libexec/audio-cpp/${p}"
        [ -f "${x}" ] || [ -f "${x}.exe" ] || _acpp_fail "libexec/audio-cpp/${p} not installed"
        [ -e "${P}/bin/${p}" ] || [ -f "${P}/bin/${p}.cmd" ] || _acpp_fail "bin/${p} launcher not installed"
    done
    [ -f "${P}/libexec/audio-cpp/espeak-ng-data.bin" ] || _acpp_fail "libexec/audio-cpp/espeak-ng-data.bin not installed"
    [ -f "${P}/share/audio-cpp/samples/librispeech_test_clean_6930-75918-0000.wav" ] \
        || _acpp_fail "share/audio-cpp/samples not installed"
    echo "  OK: programs, launchers, eSpeak data and sample installed"

    # On Windows the launchers are .cmd shims; run the programs directly
    # there, with the prefix's bin/ (cuBLAS) on PATH as the shim sets it.
    local run
    if [ -f "${P}/bin/audiocpp_cli.cmd" ]; then
        export PATH="${P}/bin:${PATH}"
        for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
            [ -n "${d}" ] && export PATH="${PATH}:${d}/bin"
        done
        run="${P}/libexec/audio-cpp/audiocpp_cli.exe"
    else
        local lib_add=""
        for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
            [ -n "${d}" ] && lib_add="${lib_add:+${lib_add}:}${d}/lib"
        done
        [ -n "${lib_add}" ] && export LD_LIBRARY_PATH="${lib_add}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
        run="${P}/bin/audiocpp_cli"
    fi

    local out
    out="$(mktemp)"
    # shellcheck disable=SC2064
    trap "rm -f '${out}'" EXIT
    "${run}" --version > "${out}" 2>&1 || { cat "${out}"; _acpp_fail "audiocpp_cli --version exited non-zero"; }
    echo "  OK: audiocpp_cli --version: $(head -n 1 "${out}")"
    "${run}" --list-devices > "${out}" 2>&1 || { cat "${out}"; _acpp_fail "audiocpp_cli --list-devices exited non-zero"; }
    sed 's/^/    /' "${out}"
    grep -q -i 'cpu' "${out}" || _acpp_fail "--list-devices shows no CPU device"
    echo "  OK: CPU device listed"

    if [[ "${variant}" == "cuda" ]]; then
        [ -n "$(find "${P}/libexec/audio-cpp" -maxdepth 1 \( -name 'libggml-cuda.so' -o -name 'ggml-cuda.dll' \))" ] \
            || _acpp_fail "libexec/audio-cpp has no CUDA backend module (libggml-cuda.so / ggml-cuda.dll)"
        echo "  OK: CUDA backend module installed"
        local smi=""
        if command -v nvidia-smi >/dev/null 2>&1; then
            smi="nvidia-smi"
        elif [ -n "${SYSTEMROOT:-}" ] && [ -x "$(cygpath -u "${SYSTEMROOT}" 2>/dev/null)/System32/nvidia-smi.exe" ]; then
            smi="$(cygpath -u "${SYSTEMROOT}")/System32/nvidia-smi.exe"
        fi
        if [ -n "${smi}" ] && "${smi}" -L 2>/dev/null | grep -q '^GPU '; then
            grep -q -i 'cuda' "${out}" || _acpp_fail "this host has an NVIDIA GPU, but --list-devices shows no CUDA device"
            echo "  OK: CUDA device listed"
        else
            echo "  SKIP: no NVIDIA GPU here (nvidia-smi -L), so the CUDA device is not checked"
        fi
    fi
    echo "-- ${name} test passed --"
}
