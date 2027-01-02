#!/usr/bin/env bash
# recipes/alsa-lib/build.sh — build alsa-lib 1.2.16 (libasound) with autotools.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

export PATH="${CVC_DEPS_PREFIX}/bin${CVC_BUILD_PREFIX:+:${CVC_BUILD_PREFIX}/bin}:${PATH}"
export PKG_CONFIG_PATH="${CVC_DEPS_PREFIX}/lib/pkgconfig:${CVC_DEPS_PREFIX}/libdata/pkgconfig:${CVC_DEPS_PREFIX}/share/pkgconfig${CVC_BUILD_PREFIX:+:${CVC_BUILD_PREFIX}/lib/pkgconfig:${CVC_BUILD_PREFIX}/libdata/pkgconfig:${CVC_BUILD_PREFIX}/share/pkgconfig}${PKG_CONFIG_PATH:+:${PKG_CONFIG_PATH}}"
export CPPFLAGS="-I${CVC_DEPS_PREFIX}/include${CPPFLAGS:+ ${CPPFLAGS}}"
_origin_rpath="$(cvc_make_origin_rpath)"    # assigned alone so a missing helper stops the build
export LDFLAGS="-L${CVC_DEPS_PREFIX}/lib ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

_link=(--enable-shared --disable-static)
[[ "${CVC_LINK:-shared}" == "static" ]] && _link=(--disable-shared --enable-static)

# The debug information (configure's default -g -O2, kept) names the source
# tree, which is under the job's scratch directory: DW_AT_comp_dir and the line
# tables. Map it to /usr/src/alsa-lib-<version>, so no byte of the library names
# the job's directory (a copied libasound.so.2 is refused for that; cvc.5).
_src_real="$(cd "${CVC_SOURCE_DIR}" && pwd -P)"
_map="-ffile-prefix-map=${CVC_SOURCE_DIR}=/usr/src/alsa-lib-${CVC_VERSION}"
[[ "${_src_real}" != "${CVC_SOURCE_DIR}" ]] \
    && _map+=" -ffile-prefix-map=${_src_real}=/usr/src/alsa-lib-${CVC_VERSION}"
export CFLAGS="${CFLAGS--g -O2} ${_map}"

cd "${CVC_SOURCE_DIR}"
# alsa-lib ships a pre-generated ./configure — no autoreconf needed.
# --disable-python: don't pull in a python interpreter / build the mixer pymods.
# --disable-old-symbols: drop obsolete versioned symbols we don't need.
#
# relocatable-config-dir.patch makes libasound find its config tree from its own
# .so location at runtime (dladdr: <origin>/../share/alsa, cvc.2), and
# relocatable-plugin-and-ucm-dirs.patch does the same for the plugin and UCM
# directories, then tries the system's (cvc.4).
#
# Behind those lookups are the compiled-in ALSA_CONFIG_DIR (snd_config_topdir()
# when there is no <origin>/../share/alsa/alsa.conf; UCM after it) and
# ALSA_PLUGIN_DIR (snd_dlpath() when no plugin directory exists). configure
# writes them from --prefix into include/config.h: the job's install dir under
# /tmp, which no consumer has and any local user can create. So a libasound.so.2
# copied without its share/alsa (CVC-DBG's headless Chromium) read alsa.conf,
# and loaded plugins, from there. --with-configdir cannot fix it: make install
# puts the config tree there too. Instead config.h's values become the system's
# (cvc.5): /usr/share/alsa, and /usr/lib/alsa-lib, the last plugin directory the
# patch tries. ALSA_PKGCONF_DIR is used by no C code and goes, so a new use
# cannot compile. The Makefiles install from their own @ALSA_CONFIG_DIR@, so
# the package's layout does not change.
./configure --prefix="${CVC_INSTALL_DIR}" "${_link[@]}" \
    --disable-python \
    --disable-old-symbols

_config_h="${CVC_SOURCE_DIR}/include/config.h"
sed -i \
    -e 's|^#define ALSA_CONFIG_DIR .*|#define ALSA_CONFIG_DIR "/usr/share/alsa"|' \
    -e 's|^#define ALSA_PLUGIN_DIR .*|#define ALSA_PLUGIN_DIR "/usr/lib/alsa-lib"|' \
    -e '/^#define ALSA_PKGCONF_DIR /d' \
    "${_config_h}"
check_config_h() {
    grep -qx '#define ALSA_CONFIG_DIR "/usr/share/alsa"' "${_config_h}" \
        && grep -qx '#define ALSA_PLUGIN_DIR "/usr/lib/alsa-lib"' "${_config_h}" \
        && ! grep -q -F -- "${CVC_INSTALL_DIR}" "${_config_h}" \
        || { echo "error: include/config.h ($1) still names the install dir or lacks the system dirs:" >&2
             grep -n 'ALSA_.*_DIR' "${_config_h}" >&2; exit 1; }
}
check_config_h "after configure"

make -j "${CVC_JOBS}"
check_config_h "after make"    # make rewrites it from config.h.in if its stamp is stale
make install

# Strip libtool archives (.la): they embed the dependency's absolute build-prefix
# path, which is gone after cvcpkg relocates the prefix, so a downstream libtool
# link fails with "not a valid libtool archive". The .so + pkg-config .pc carry
# the real link info; nothing needs the .la.
find "${CVC_INSTALL_DIR}" -name '*.la' -delete

cvc_rewrite_install_paths
