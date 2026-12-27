#!/usr/bin/env bash
# recipes/mujoco/build-wasm.sh — cross-compile MuJoCo to wasm with Emscripten
# (platform wasm, and wasm-mt when CVC_WASM_THREADS=1).
#
# Upstream supports Emscripten directly: its top-level CMakeLists.txt builds
# libmujoco as a STATIC library under EMSCRIPTEN and adds wasm/, the official
# Embind JavaScript/TypeScript bindings (published on npm as @mujoco/mujoco).
# This bundle ships both halves:
#
#   * share/mujoco/wasm/mujoco.{js,wasm,d.ts} (+ mujoco.wasm.map): the JS
#     bindings, an ES module whose default export is `loadMujoco`.  Same build
#     flags as upstream's npm package (MODULARIZE, EXPORT_ES6, FORCE_FILESYSTEM,
#     memory growth, exceptions on).
#   * lib/libmujoco.a + include/mujoco/ + lib/cmake/mujoco/: for C++ programs
#     compiled to wasm (Ariadne's web hosts link C++, not the Embind layer).
#     Upstream installs nothing under EMSCRIPTEN, so this script collects the
#     archives itself.  The third-party archives libmujoco needs (libccd,
#     tinyxml2, qhullstatic_r, tinyobjloader, miniz; lodepng is an OBJECT
#     library already inside libmujoco.a) go to
#     lib/mujoco/, NOT lib/, so they cannot shadow a cvcpkg tinyxml2 or qhull
#     package in a flat prefix.  The hand-written mujocoConfig.cmake links
#     libmujoco.a WHOLE_ARCHIVE (CMake >= 3.24): the OBJ/STL/gmsh mesh decoders
#     register themselves from static initialisers (mjPLUGIN_LIB_INIT) that a
#     plain static link drops, after which every mesh asset fails to load.
#     Upstream's JS link uses -Wl,--whole-archive for the same reason.
#
# Threads: upstream's MUJOCO_WASM_THREADS defaults to ON (-pthread everywhere,
# PTHREAD_POOL_SIZE=navigator.hardwareConcurrency).  It is pinned OFF for the
# wasm platform and ON for wasm-mt, because emscripten refuses to link
# -pthread objects into a non-shared-memory program and vice versa — exactly
# the split the wasm / wasm-mt platforms exist for.  A wasm-mt page must be
# served cross-origin isolated (COOP: same-origin, COEP: require-corp).
#
# DWARF stripped (cvc.6): share/mujoco/wasm/mujoco.wasm ships without its .debug_*
# sections (6.5 MB rather than 9.8 MB; 1.27 MB rather than 2.00 MB with brotli).
# Its names and source map stay.
#
# miniz renamed (cvc.5): wasm/miniz_rename.h is forced into every compile, so
# MuJoCo's miniz is cvc_mujoco_mz_* and so on.  The wasm assimp bundle has miniz
# built into its zip.c, and a program linking both (Ariadne's ariglx-web) met
# every mz_*/tdefl_*/tinfl_* symbol twice.  After the build, every global symbol
# libminiz.a defines must carry the prefix, and libmujoco.a must call none
# without it: a miniz update that adds a symbol fails here, not in a consumer.
#
# Not built: MuJoCo Studio for the web (MUJOCO_BUILD_STUDIO, Filament + host
# tools), the wasm benchmark/tests (MUJOCO_BUILD_TESTS_WASM).  The engine
# plugins (actuator/sensor/sdf) are shared-library plugins upstream skips under
# EMSCRIPTEN.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/../_common/env-wasm.sh"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/deps.sh"

_threads=OFF
[[ "${CVC_WASM_THREADS:-0}" == "1" ]] && _threads=ON
echo "mujoco: wasm build, MUJOCO_WASM_THREADS=${_threads}"

# CMake takes CFLAGS/CXXFLAGS from the environment at its first configure.
_rename_h="${SCRIPT_DIR}/wasm/miniz_rename.h"
export CFLAGS="${CFLAGS:+${CFLAGS} }-include ${_rename_h}"
export CXXFLAGS="${CXXFLAGS:+${CXXFLAGS} }-include ${_rename_h}"

mj_fetch_deps
mj_provide_tsc   # --emit-tsd (mujoco.d.ts) needs tsc; see deps.sh
mkdir -p "${CVC_BUILD_DIR}"
_log="${CVC_BUILD_DIR}/mujoco-build.log"
# Upstream writes the JS bindings to <source>/wasm/dist; start from an empty one.
rm -rf "${CVC_SOURCE_DIR}/wasm/dist"
cvc_cmake_build \
    -DCMAKE_INSTALL_LIBDIR=lib \
    -DMUJOCO_WASM_THREADS="${_threads}" \
    -DMUJOCO_BUILD_TESTS_WASM=OFF \
    -DMUJOCO_BUILD_STUDIO=OFF \
    -DMUJOCO_USE_FILAMENT=OFF \
    -DMUJOCO_CMAKE_DEP_CACHE="${MJ_DEP_CACHE}" \
    -DFETCHCONTENT_SOURCE_DIR_MARCHINGCUBECPP="${MJ_MARCHINGCUBECPP_DIR}" \
    2>&1 | tee "${_log}"
mj_check_no_git_fetch "${_log}"

# ── JS bindings ────────────────────────────────────────────────────────────
_dist="${CVC_SOURCE_DIR}/wasm/dist"
_js="${CVC_INSTALL_DIR}/share/mujoco/wasm"
mkdir -p "${_js}"
for _f in mujoco.js mujoco.wasm mujoco.d.ts; do
    [[ -f "${_dist}/${_f}" ]] || { echo "mujoco: ${_dist}/${_f} was not built" >&2; exit 1; }
    cp -f "${_dist}/${_f}" "${_js}/"
done
[[ -f "${_dist}/mujoco.wasm.map" ]] && cp -f "${_dist}/mujoco.wasm.map" "${_js}/"
# DWARF out of the module (cvc.6).  Upstream's build leaves its .debug_* sections in
# mujoco.wasm: 3.3 MB of 4.0.0's 9.8 MB, which a page downloads and never reads.  Only
# those go; the code, the name section (function names in stack traces) and the
# source map (mujoco.wasm.map, sourceMappingURL) stay as built.
"${EMSDK}/upstream/bin/llvm-objcopy" --strip-debug "${_js}/mujoco.wasm"
if "${EMSDK}/upstream/bin/llvm-objdump" --section-headers "${_js}/mujoco.wasm" \
        | awk '{ print $2 }' | grep -q '^\.debug_'; then
    echo "mujoco: share/mujoco/wasm/mujoco.wasm still has .debug_* sections" >&2
    exit 1
fi
cp -f "${CVC_SOURCE_DIR}/wasm/README.md" "${_js}/README.md"
# Upstream's wasm/CMakeLists.txt also installs mujoco.js to bin/ (its install
# DESTINATION variable is never set); share/mujoco/wasm/ is the one copy shipped.
rm -f "${CVC_INSTALL_DIR}/bin/mujoco.js" "${CVC_INSTALL_DIR}/bin/mujoco.wasm"
rmdir "${CVC_INSTALL_DIR}/bin" 2>/dev/null || true

# ── static libraries, headers, CMake package ───────────────────────────────
_find_one() {   # _find_one <archive-name>: exactly one match under the build tree
    local hits=() h
    while IFS= read -r -d '' h; do hits+=("${h}"); done \
        < <(find "${CVC_BUILD_DIR}" -type f -name "$1" -print0)
    [[ ${#hits[@]} -eq 1 ]] || { echo "mujoco: expected one $1, found ${#hits[@]}" >&2; return 1; }
    printf '%s\n' "${hits[0]}"
}
mkdir -p "${CVC_INSTALL_DIR}/lib/mujoco" "${CVC_INSTALL_DIR}/include/mujoco"
cp -f "$(_find_one libmujoco.a)" "${CVC_INSTALL_DIR}/lib/libmujoco.a"
# lodepng is an OBJECT library upstream: its objects are already in libmujoco.a.
_deplibs="ccd tinyxml2 qhullstatic_r tinyobjloader miniz"
for _d in ${_deplibs}; do
    cp -f "$(_find_one "lib${_d}.a")" "${CVC_INSTALL_DIR}/lib/mujoco/lib${_d}.a"
done
cp -f "$(_find_one librender_noop.a)" "${CVC_INSTALL_DIR}/lib/mujoco/librender_noop.a"   # mujoco::render_noop

# Its miniz is all renamed (miniz_rename.h above).
_nm="${EMSDK}/upstream/bin/llvm-nm"
_plain="$("${_nm}" -g --defined-only "${CVC_INSTALL_DIR}/lib/mujoco/libminiz.a" \
          | awk 'NF >= 3 && $3 !~ /^cvc_mujoco_/ { print $3 }' | sort -u)"
[[ -z "${_plain}" ]] || {
    echo "mujoco: libminiz.a defines symbols wasm/miniz_rename.h does not rename:" >&2
    echo "${_plain}" >&2
    exit 1
}
_plain="$("${_nm}" -u "${CVC_INSTALL_DIR}/lib/libmujoco.a" \
          | awk '{ print $NF }' | grep -E '^(mz_|tdefl_|tinfl_|miniz_)' | sort -u || true)"
[[ -z "${_plain}" ]] || {
    echo "mujoco: libmujoco.a calls miniz by its own names:" >&2
    echo "${_plain}" >&2
    exit 1
}
cp -f "${CVC_SOURCE_DIR}"/include/mujoco/*.h "${CVC_INSTALL_DIR}/include/mujoco/"

# The version upstream's project() declares, e.g. "VERSION 4.0.0".
_ver="$(sed -n 's/^[[:space:]]*VERSION[[:space:]]\{1,\}\([0-9][0-9.]*\)[[:space:]]*$/\1/p' \
        "${CVC_SOURCE_DIR}/CMakeLists.txt" | head -n 1)"
[[ -n "${_ver}" ]] || { echo "mujoco: could not read the version from CMakeLists.txt" >&2; exit 1; }
_cmk="${CVC_INSTALL_DIR}/lib/cmake/mujoco"
mkdir -p "${_cmk}"
for _t in mujocoConfig mujocoConfigVersion; do
    sed -e "s/@MUJOCO_VERSION@/${_ver}/g" \
        -e "s/@MUJOCO_WASM_THREADS@/${_threads}/g" \
        -e "s/@MUJOCO_DEP_LIBS@/${_deplibs}/g" \
        "${SCRIPT_DIR}/wasm/${_t}.cmake.in" > "${_cmk}/${_t}.cmake"
done

mj_install_licenses "${CVC_INSTALL_DIR}/share/licenses/mujoco"
cvc_rewrite_install_paths
