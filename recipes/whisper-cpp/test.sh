#!/usr/bin/env bash
# recipes/whisper-cpp/test.sh — check the installed programs run and, in the
# shared build, that ggml finds and loads a CPU backend module from bin/.
#
# No model ships with this package, so nothing is transcribed here; each
# whisper-cpp-model-* package's test transcribes share/whisper-cpp/samples/
# jfk.wav with its model.  `whisper-bench -w 1` (a memcpy benchmark, a few
# seconds, no model) loads the ggml backends first (ggml_backend_load_all())
# and logs "load_backend: loaded CPU backend from <path>".  In the shared build
# the test needs that line: a missing or unloadable module would otherwise go
# unnoticed until a user runs a model.  (whisper-cli is no use for this: it
# checks the model file exists before it loads any backend.)
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
P="${CVC_INSTALL_DIR}"

fail() { echo "FAIL: $*"; exit 1; }

echo "-- whisper-cpp test --"

prog() {
    local x
    for x in "${P}/bin/$1" "${P}/bin/$1.exe"; do
        if [ -f "${x}" ] && [ -x "${x}" ]; then
            echo "${x}"
            return 0
        fi
    done
    return 1
}

for p in whisper-cli whisper-server whisper-bench whisper-quantize \
         whisper-vad-speech-segments parakeet-cli parakeet-quantize; do
    prog "${p}" >/dev/null || fail "bin/${p} not installed"
done
[ -f "${P}/share/whisper-cpp/samples/jfk.wav" ] || fail "share/whisper-cpp/samples/jfk.wav not installed"
echo "  OK: programs and sample installed"

cli="$(prog whisper-cli)"
export PATH="${P}/bin:${PATH}"
export LD_LIBRARY_PATH="${P}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"

"${cli}" --help > /dev/null 2>&1 || fail "whisper-cli --help exited non-zero"
echo "  OK: whisper-cli --help"

out="$(mktemp)"
trap 'rm -f "${out}"' EXIT
"$(prog whisper-bench)" -w 1 -t 1 > "${out}" 2>&1 || { cat "${out}"; fail "whisper-bench -w 1 exited non-zero"; }
echo "  OK: whisper-bench -w 1"

# The shared build installs the modules as bin/libggml-cpu-<level>.so/.dylib
# (bin/ggml-cpu-<level>.dll on Windows); the static build has none.
modules="$(find "${P}/bin" -maxdepth 1 -name '*ggml-cpu-*' | wc -l | tr -d ' ')"
if [ "${modules}" -eq 0 ]; then
    echo "  OK: no CPU backend modules (static build), nothing to load"
else
    echo "  ${modules} CPU backend modules in bin/"
    loaded="$(grep -E 'loaded CPU backend from' "${out}" || true)"
    if [ -z "${loaded}" ]; then
        cat "${out}"
        fail "whisper-bench loaded no CPU backend module from bin/"
    fi
    echo "  OK: ${loaded}"
fi

echo "-- whisper-cpp test passed --"
