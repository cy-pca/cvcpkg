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

cd "${CVC_SOURCE_DIR}"
# alsa-lib ships a pre-generated ./configure — no autoreconf needed.
# --disable-python: don't pull in a python interpreter / build the mixer pymods.
# --disable-old-symbols: drop obsolete versioned symbols we don't need.
#
# The config dir is NOT fixed via --prefix/--with-configdir: autotools bakes
# whatever we pass as an ABSOLUTE compiled-in ALSA_CONFIG_DIR, and the prefix
# here is an ephemeral build sandbox that no longer exists after cvcpkg
# relocates the package. relocatable-config-dir.patch instead makes libasound
# resolve its config tree from its own .so location at runtime (dladdr), so it
# works at any consumer prefix. See the cvc.2 note in recipe.yaml.
# relocatable-plugin-and-ucm-dirs.patch does the same for the plugin and UCM
# directories, falling back to the system's (cvc.4).
./configure --prefix="${CVC_INSTALL_DIR}" "${_link[@]}" \
    --disable-python \
    --disable-old-symbols
make -j "${CVC_JOBS}"
make install

# Strip libtool archives (.la): they embed the dependency's absolute build-prefix
# path, which is gone after cvcpkg relocates the prefix, so a downstream libtool
# link fails with "not a valid libtool archive". The .so + pkg-config .pc carry
# the real link info; nothing needs the .la.
find "${CVC_INSTALL_DIR}" -name '*.la' -delete

cvc_rewrite_install_paths
