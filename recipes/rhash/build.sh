#!/usr/bin/env bash
# recipes/rhash/build.sh -- LibRHash only (no rhash program), with RHash's own configure and make:
# the shared library and the static one, without OpenSSL or gettext, so it depends on nothing.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

cd "${CVC_SOURCE_DIR}"
libs=(--enable-lib-static --enable-lib-shared)
[[ "${CVC_LINK}" == "static" ]] && libs=(--enable-lib-static --disable-lib-shared)
./configure --prefix="${CVC_INSTALL_DIR}" --libdir="${CVC_INSTALL_DIR}/lib" \
    --disable-openssl --disable-gettext "${libs[@]}" \
    --extra-cflags="${CFLAGS:-} ${CPPFLAGS:-}" --extra-ldflags="${LDFLAGS:-}"
if [[ "${CVC_LINK}" == "static" ]]; then
    make -j "${CVC_JOBS}" lib-static
    make install-lib-static install-lib-headers
else
    make -j "${CVC_JOBS}" lib-shared lib-static
    make install-lib-shared install-lib-so-link install-lib-static install-lib-headers
fi
install -d "${CVC_INSTALL_DIR}/share/licenses/rhash"
install -m 0644 COPYING "${CVC_INSTALL_DIR}/share/licenses/rhash/COPYING"
