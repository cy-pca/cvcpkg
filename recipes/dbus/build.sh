#!/usr/bin/env bash
# recipes/dbus/build.sh — build libdbus-1 (D-Bus 1.16.6) with Meson: the client
# library only, no message bus daemon or tools.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

# meson/ninja/pkg-config/python3 come from the build prefix, then the deps prefix.
export PATH="${CVC_BUILD_PREFIX:+${CVC_BUILD_PREFIX}/bin:}${CVC_DEPS_PREFIX}/bin:${PATH}"

_default_lib=shared
[[ "${CVC_LINK:-shared}" == "static" ]] && _default_lib=static

_dump_meson_log() {
    local _log="${CVC_BUILD_DIR}/meson-logs/meson-log.txt"
    echo "----- meson-log.txt (${_log}) -----" >&2
    if [ -f "${_log}" ]; then tail -n 300 "${_log}" >&2; else echo "(no meson log)" >&2; fi
    echo "-----------------------------------" >&2
}

cd "${CVC_SOURCE_DIR}"

# Paths libdbus-1 compiles in (meson.build, "Paths and directories"): the system
# bus address, from system_socket; the machine-id file, from localstatedir; the
# runtime dir.  All are set to the system's, so none names the job's install dir
# (/tmp/cvcpkg-builder/..., which the pack gate refuses: /tmp is world-writable).
# The data and bin dirs are compiled only into the daemon's and the X11
# autolaunch code, and neither is built.
meson setup "${CVC_BUILD_DIR}" \
    --wrap-mode=nofallback \
    --prefix="${CVC_INSTALL_DIR}" \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --buildtype=release \
    --libdir=lib \
    --default-library="${_default_lib}" \
    -Dc_link_args="-Wl,-rpath,\$ORIGIN" \
    -Druntime_dir=/run \
    -Dsystem_socket=/run/dbus/system_bus_socket \
    -Dmessage_bus=false \
    -Dtools=false \
    -Duser_session=false \
    -Dsystemd=disabled \
    -Dx11_autolaunch=disabled \
    -Dselinux=disabled \
    -Dapparmor=disabled \
    -Dlibaudit=disabled \
    -Dlaunchd=disabled \
    -Dmodular_tests=disabled \
    -Dinstalled_tests=false \
    -Ddoxygen_docs=disabled \
    -Dducktype_docs=disabled \
    -Dxml_docs=disabled \
    -Dqt_help=disabled \
    -Dvalgrind=disabled || { _dump_meson_log; exit 1; }

ninja -C "${CVC_BUILD_DIR}" -j "${CVC_JOBS}"
ninja -C "${CVC_BUILD_DIR}" install

# What meson installs besides the library: share/dbus-1 (empty service dirs and
# the config DTDs) and the docs.  None of it is packaged; remove it so nothing
# unpackaged can carry the install dir.
rm -rf "${CVC_INSTALL_DIR}/share/dbus-1" "${CVC_INSTALL_DIR}/share/xml" \
       "${CVC_INSTALL_DIR}/share/doc" "${CVC_INSTALL_DIR}/libexec" \
       "${CVC_INSTALL_DIR}/lib/systemd" "${CVC_INSTALL_DIR}/lib/sysusers.d" \
       "${CVC_INSTALL_DIR}/lib/tmpfiles.d"

# The compiled-in system paths, checked where they end up: a library that
# still names the install dir would be refused at pack time anyway, but this
# says which path it was.
if [[ "${_default_lib}" == shared ]]; then
    _lib="$(readlink -f "${CVC_INSTALL_DIR}/lib/libdbus-1.so.3")"
else
    _lib="${CVC_INSTALL_DIR}/lib/libdbus-1.a"
fi
for _s in 'unix:path=/run/dbus/system_bus_socket' '/var/lib/dbus/machine-id'; do
    grep -q -a -F -- "${_s}" "${_lib}" || { echo "dbus: ${_lib##*/} lacks '${_s}'" >&2; exit 1; }
done
if grep -q -a -F -- "${CVC_INSTALL_DIR}" "${_lib}"; then
    echo "dbus: ${_lib##*/} names the install dir ${CVC_INSTALL_DIR}" >&2
    exit 1
fi

cvc_rewrite_install_paths
