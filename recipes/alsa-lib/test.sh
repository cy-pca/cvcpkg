#!/usr/bin/env bash
# recipes/alsa-lib/test.sh — check the installed libasound names no directory of
# the build and falls back only to the system's:
#   - no byte of any packaged file (any ELF section, debug info included) names
#     the builders' /tmp scratch root, the install dir or the job's work dir; the
#     compiled-in fallbacks are /usr/share/alsa and /usr/lib/alsa-lib;
#   - alsa.pc is version 1.2.16 and names no absolute install directory;
#   - from a moved copy of the prefix, snd_config_topdir() is the copy's
#     share/alsa and the "null" PCM opens from its alsa.conf; snd_dlpath() uses
#     <libdir>/alsa-lib when it exists, else the system's plugin directory;
#   - a libasound.so.2 copied without its share/alsa (how CVC-DBG's headless
#     Chromium loads it) uses /usr/share/alsa and the system's plugin directory;
#   - ALSA_CONFIG_DIR and ALSA_PLUGIN_DIR still override;
#   - libasound.so.2 has only $ORIGIN RUNPATH entries and needs only glibc.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=1.2.16
echo "-- alsa-lib test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in include/alsa/asoundlib.h include/asoundlib.h include/sys/asoundlib.h \
         lib/pkgconfig/alsa.pc share/alsa/alsa.conf; do
    test -f "${P}/${f}" || fail "${f} missing"
done
if [[ -e "${P}/lib/libasound.so.2" ]]; then
    link=shared
    lib="$(readlink -f "${P}/lib/libasound.so.2")"
elif [[ -f "${P}/lib/libasound.a" ]]; then
    link=static
    lib="${P}/lib/libasound.a"
else
    fail "neither lib/libasound.so.2 nor lib/libasound.a installed"
fi
grep -q "^Version: ${VERSION}\$" "${P}/lib/pkgconfig/alsa.pc" \
    || fail "alsa.pc is not version ${VERSION}"
if grep -q -F -- "${P}" "${P}/lib/pkgconfig/alsa.pc"; then
    fail "alsa.pc names the install directory ${P}"
fi
[[ -z "$(find "${P}" -name '*.la')" ]] || fail "libtool archives installed"
ok "headers, alsa.pc (${VERSION}), share/alsa/alsa.conf and the ${link} library present"

# --- no build directory in the package --------------------------------------
# The job's directories: the builders' scratch root, the install dir, the work
# dir around it when that is a cvcpkg scratch dir (it holds the source tree),
# and the dependency prefixes when they are scratch dirs too.  Every packaged
# file is read whole, as grep -a reads it, not only the sections the pack gate
# counts: a copied libasound.so.2 is refused for any such byte.  The first two
# are spelled in pieces because the bundle carries this script too
# (share/libcvc-deps/alsa-lib/recipe/), and it must not match them either.
needles=("/tmp/cvcpkg""-builder/" "cvcpkg""-job-" "${P}")
_work="${P%/*}"
case "${_work##*/}" in cvcpkg-*) needles+=("${_work}") ;; esac
for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
    d="${d%/}"
    case "${d}" in /tmp/?*|*/cvcpkg-*) needles+=("${d}") ;; esac
done
_pat=()
for n in "${needles[@]}"; do _pat+=(-e "${n}"); done
_dirs=()
for d in lib include share; do [[ -d "${P}/${d}" ]] && _dirs+=("${P}/${d}"); done
nfiles="$(find "${_dirs[@]}" -type f | wc -l)"
hits="$(find "${_dirs[@]}" -type f -exec grep -l -a -F "${_pat[@]}" {} + || true)"
if [[ -n "${hits}" ]]; then
    while IFS= read -r h; do
        echo "  ${h#"${P}/"}:" >&2
        grep -a -o -F "${_pat[@]}" "${h}" | sort | uniq -c | sed 's/^/      /' >&2
    done <<<"${hits}"
    fail "packaged files name a build directory (${needles[*]})"
fi
ok "no build directory in ${nfiles} packaged files (${needles[*]})"
# ALSA_CONFIG_DIR "/ucm2" is UCM's last resort (only that leaves this string);
# /usr/lib/alsa-lib is ALSA_PLUGIN_DIR and the patch's last plugin directory.
for s in /usr/share/alsa/ucm2 /usr/lib/alsa-lib; do
    grep -q -a -F -- "${s}" "${lib}" || fail "${lib##*/} lacks the compiled-in fallback ${s}"
done
ok "${lib##*/} has the system fallbacks /usr/share/alsa/ucm2 and /usr/lib/alsa-lib"

# --- the directories libasound uses --------------------------------------------
# The system plugin directory relocatable-plugin-and-ucm-dirs.patch picks: the
# first of these that exists, else ALSA_PLUGIN_DIR, which build.sh makes
# /usr/lib/alsa-lib.
case "$(uname -m)" in
    x86_64)  _sys=(/usr/lib/x86_64-linux-gnu/alsa-lib /usr/lib64/alsa-lib /usr/lib/alsa-lib) ;;
    aarch64) _sys=(/usr/lib/aarch64-linux-gnu/alsa-lib /usr/lib64/alsa-lib /usr/lib/alsa-lib) ;;
    *)       fail "no multiarch name for $(uname -m) in this test" ;;
esac
sys_plugins=/usr/lib/alsa-lib
for d in "${_sys[@]}"; do
    if [[ -d "${d}" && -x "${d}" ]]; then sys_plugins="${d}"; break; fi
done
echo "  system plugin directory here: ${sys_plugins}"

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy" "${T}/home"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"

pc() { PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" PKG_CONFIG_PATH="" pkg-config "$@"; }
v="$(pc --modversion alsa)" || fail "pkg-config cannot read the copy's alsa.pc"
[[ "${v}" == "${VERSION}" ]] || fail "pkg-config says alsa ${v}, not ${VERSION}"
_static=()
[[ "${link}" == static ]] && _static=(--static)
read -r -a cflags <<<"$(pc --cflags alsa)"
read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs alsa)"
ok "pkg-config reads the copy's alsa.pc: ${cflags[*]} ${libs[*]}"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <alsa/asoundlib.h>

/* Print the config tree and plugin path libasound uses; with an argument,
 * also open the "null" PCM, which alsa.conf defines and needs no device. */
int main(int argc, char **argv)
{
    char plugin[4096];
    snd_pcm_t *pcm;
    int err;

    (void)argv;
    printf("version=%s\n", snd_asoundlib_version());
    printf("topdir=%s\n", snd_config_topdir());
    if (snd_dlpath(plugin, sizeof(plugin), "libasound_module_pcm_cvcpkg.so") < 0)
        return 2;
    printf("plugin=%s\n", plugin);
    if (argc > 1) {
        err = snd_pcm_open(&pcm, "null", SND_PCM_STREAM_PLAYBACK, 0);
        if (err < 0) {
            fprintf(stderr, "snd_pcm_open(null): %s\n", snd_strerror(err));
            return 3;
        }
        printf("pcm=%s\n", snd_pcm_name(pcm));
        snd_pcm_close(pcm);
    }
    return 0;
}
C

mkdir -p "${M}/bin"
"${CC_BIN}" -O2 -Wall -Werror "${cflags[@]}" "${T}/check.c" -o "${M}/bin/alsa-check" \
    "${libs[@]}" -Wl,-rpath,'$ORIGIN/../lib' \
    || fail "the consumer does not build against the copy's libasound"
ok "a consumer builds against the copy's header and ${link} library"

mv "${M}" "${T}/moved"
M="${T}/moved"

# run [VAR=VALUE...] PROGRAM [ARGS...]: no ALSA variables, no LD_LIBRARY_PATH
# and no user config (an empty HOME) but the ones given.
run() {
    env -u LD_LIBRARY_PATH -u LD_PRELOAD -u ALSA_CONFIG_DIR -u ALSA_PLUGIN_DIR \
        -u ALSA_CONFIG_UCM2 -u ALSA_CONFIG_UCM -u XDG_CONFIG_HOME \
        HOME="${T}/home" "$@" 2>&1
}
field() { sed -n "s/^$1=//p" <<<"$2"; }
real() { (cd "$1" && pwd -P); }

# 1. The whole prefix, moved: the copy's own config tree, the system's plugins.
out="$(run "${M}/bin/alsa-check" open)" || fail "the consumer, from the moved copy:"$'\n'"${out}"
[[ "$(field version "${out}")" == "${VERSION}" ]] || fail "snd_asoundlib_version() is not ${VERSION}:"$'\n'"${out}"
top="$(field topdir "${out}")"
[[ -d "${top}" && "$(real "${top}")" == "$(real "${M}/share/alsa")" ]] \
    || fail "snd_config_topdir() is '${top}', not the moved copy's share/alsa"
[[ "$(field plugin "${out}")" == "${sys_plugins}/libasound_module_pcm_cvcpkg.so" ]] \
    || fail "snd_dlpath() is '$(field plugin "${out}")', not under ${sys_plugins}"
[[ "$(field pcm "${out}")" == null ]] || fail "the null PCM did not open:"$'\n'"${out}"
ok "moved prefix: config ${top}, plugins ${sys_plugins}, the null PCM opens"

# 2. The environment still overrides both.
out="$(run ALSA_CONFIG_DIR="${T}/conf" ALSA_PLUGIN_DIR="${T}/plugins" "${M}/bin/alsa-check")" \
    || fail "the consumer, with ALSA_CONFIG_DIR and ALSA_PLUGIN_DIR:"$'\n'"${out}"
[[ "$(field topdir "${out}")" == "${T}/conf" ]] \
    || fail "ALSA_CONFIG_DIR does not override: '$(field topdir "${out}")'"
[[ "$(field plugin "${out}")" == "${T}/plugins/libasound_module_pcm_cvcpkg.so" ]] \
    || fail "ALSA_PLUGIN_DIR does not override: '$(field plugin "${out}")'"
ok "ALSA_CONFIG_DIR and ALSA_PLUGIN_DIR override"

if [[ "${link}" == shared ]]; then
    # 3. A plugin directory beside the library comes before the system's.
    mkdir "${M}/lib/alsa-lib"
    out="$(run "${M}/bin/alsa-check")" || fail "the consumer, with lib/alsa-lib:"$'\n'"${out}"
    pl="$(field plugin "${out}")"
    [[ "$(real "${pl%/*}")" == "$(real "${M}/lib/alsa-lib")" ]] \
        || fail "snd_dlpath() is '${pl}', not in the moved copy's lib/alsa-lib"
    rmdir "${M}/lib/alsa-lib"
    ok "a lib/alsa-lib beside the library comes first"

    # 4. libasound.so.2 copied alone onto LD_LIBRARY_PATH, as CVC-DBG's nightly
    #    does for headless Chromium: no share/alsa beside it, so the system's.
    mkdir -p "${T}/alone/lib"
    cp "${lib}" "${T}/alone/lib/libasound.so.2"
    resolved="$(run LD_LIBRARY_PATH="${T}/alone/lib" ldd "${M}/bin/alsa-check" \
        | sed -n 's/^[[:space:]]*libasound\.so\.2 => \([^ ]*\).*/\1/p')"
    [[ "$(real "${resolved%/*}")" == "$(real "${T}/alone/lib")" ]] \
        || fail "with LD_LIBRARY_PATH the consumer loads libasound from '${resolved}'"
    out="$(run LD_LIBRARY_PATH="${T}/alone/lib" "${M}/bin/alsa-check")" \
        || fail "the consumer, with libasound.so.2 alone:"$'\n'"${out}"
    [[ "$(field topdir "${out}")" == /usr/share/alsa ]] \
        || fail "a lone libasound.so.2 uses the config dir '$(field topdir "${out}")', not /usr/share/alsa"
    [[ "$(field plugin "${out}")" == "${sys_plugins}/libasound_module_pcm_cvcpkg.so" ]] \
        || fail "a lone libasound.so.2 uses the plugin path '$(field plugin "${out}")'"
    ok "a lone libasound.so.2: config /usr/share/alsa, plugins ${sys_plugins}"

    # 5. What the library itself links.
    resolved="$(run ldd "${M}/bin/alsa-check" \
        | sed -n 's/^[[:space:]]*libasound\.so\.2 => \([^ ]*\).*/\1/p')"
    [[ "$(real "${resolved%/*}")" == "$(real "${M}/lib")" ]] \
        || fail "the consumer loads libasound from '${resolved}', not the moved prefix"
    dyn="$(readelf -d "$(readlink -f "${M}/lib/libasound.so.2")")"
    soname="$(sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    [[ "${soname}" == libasound.so.2 ]] || fail "SONAME is '${soname}', not libasound.so.2"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        case "${n}" in
            libm.so.6|libdl.so.2|libpthread.so.0|librt.so.1|libc.so.6|ld-linux*.so.*) ;;
            *) fail "libasound.so.2 needs ${n}" ;;
        esac
    done
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] \
            || fail "libasound.so.2 has the RUNPATH entry '${e}'"
    done
    ok "libasound.so.2 needs ${needed//$'\n'/ }; RUNPATH '${rpath}'"
fi

echo "-- alsa-lib test passed --"
