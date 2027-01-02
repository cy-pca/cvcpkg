#!/usr/bin/env bash
# recipes/at-spi2-core/build.sh — build at-spi2-core 2.62.2's libraries (atk,
# atspi, atk-bridge) with Meson.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

# The build prefix first: its python3 is what meson's python module, the
# introspection-XML generator and glib's #!/usr/bin/env python3 tools
# (glib-mkenums, glib-genmarshal, from the deps prefix) run on.
export PATH="${CVC_BUILD_PREFIX:+${CVC_BUILD_PREFIX}/bin:}${CVC_DEPS_PREFIX}/bin:${PATH}"
export LD_LIBRARY_PATH="${CVC_DEPS_PREFIX}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"

# Only the cvcpkg prefixes' .pc files.  PKG_CONFIG_LIBDIR replaces pkg-config's
# default search path, so the optional dependencies meson probes for -- xres
# (required: false), libsystemd, dbus-glib-1 -- cannot be found in the builder's
# /usr and linked without being declared.
_pc=""
for _d in "${CVC_DEPS_PREFIX}" ${CVC_BUILD_PREFIX:+"${CVC_BUILD_PREFIX}"}; do
    _pc="${_pc:+${_pc}:}${_d}/lib/pkgconfig:${_d}/share/pkgconfig"
done
export PKG_CONFIG_LIBDIR="${_pc}"
unset PKG_CONFIG_PATH

_default_lib=shared
[[ "${CVC_LINK:-shared}" == "static" ]] && _default_lib=static

_dump_meson_log() {
    local _log="${CVC_BUILD_DIR}/meson-logs/meson-log.txt"
    echo "----- meson-log.txt (${_log}) -----" >&2
    if [ -f "${_log}" ]; then tail -n 300 "${_log}" >&2; else echo "(no meson log)" >&2; fi
    echo "-----------------------------------" >&2
}

cd "${CVC_SOURCE_DIR}"

# -Ddefault_bus=dbus-daemon -Duse_systemd=false: with the default (dbus-broker),
# a builder that has dbus-broker-launch would make bus/meson.build require
# libsystemd.  -Ddbus_daemon pins the path the (unpackaged) bus launcher would
# run, so meson does not probe the builder for one.
meson setup "${CVC_BUILD_DIR}" \
    --wrap-mode=nofallback \
    --prefix="${CVC_INSTALL_DIR}" \
    --buildtype=release \
    --libdir=lib \
    --default-library="${_default_lib}" \
    -Dc_link_args="-Wl,-rpath,\$ORIGIN" \
    -Dintrospection=disabled \
    -Ddocs=false \
    -Dgtk2_atk_adaptor=false \
    -Duse_systemd=false \
    -Ddefault_bus=dbus-daemon \
    -Ddbus_daemon=/usr/bin/dbus-daemon \
    -Ddbus_glib=disabled \
    -Dx11=enabled \
    -Datk_only=false || { _dump_meson_log; exit 1; }

ninja -C "${CVC_BUILD_DIR}" -j "${CVC_JOBS}"
ninja -C "${CVC_BUILD_DIR}" install

# Not packaged, and removed so nothing unpackaged can carry the build's paths:
# the bus launcher and registry daemon (libexec/, with SYSCONFDIR and DATADIR
# compiled in), their D-Bus services and bus config (share/dbus-1,
# share/defaults), the autostart/Xwayland session files (etc/xdg), the systemd
# user unit, the GTK module .desktop file, the Python GI override, and any
# message catalogs (share/locale; see system-locale-dir.patch).
rm -rf "${CVC_INSTALL_DIR}/libexec" "${CVC_INSTALL_DIR}/etc" \
       "${CVC_INSTALL_DIR}/share/dbus-1" "${CVC_INSTALL_DIR}/share/defaults" \
       "${CVC_INSTALL_DIR}/share/locale" "${CVC_INSTALL_DIR}/lib/systemd" \
       "${CVC_INSTALL_DIR}/lib/gnome-settings-daemon-3.0" \
       "${CVC_INSTALL_DIR}/lib/gtk-2.0"
rm -rf "${CVC_INSTALL_DIR}"/lib/python3*

# The three libraries must not name the install dir (the pack gate would refuse
# them; this says which).  Source file names (__FILE__) are relative to the build
# dir and exempt from the gate, so the build and source dirs are not checked here.
if [[ "${_default_lib}" == shared ]]; then
    _libs=(libatk-1.0.so.0 libatspi.so.0 libatk-bridge-2.0.so.0)
else
    _libs=(libatk-1.0.a libatspi.a libatk-bridge-2.0.a)
fi
for _l in "${_libs[@]}"; do
    _f="$(readlink -f "${CVC_INSTALL_DIR}/lib/${_l}")"
    [[ -f "${_f}" ]] || { echo "at-spi2-core: lib/${_l} was not installed" >&2; exit 1; }
    if grep -q -a -F -- "${CVC_INSTALL_DIR}" "${_f}"; then
        echo "at-spi2-core: ${_l} names the install dir ${CVC_INSTALL_DIR}" >&2
        exit 1
    fi
done
if [[ "${_default_lib}" == shared ]]; then
    grep -q -a -F -- '/usr/share/locale' "$(readlink -f "${CVC_INSTALL_DIR}/lib/libatspi.so.0")" \
        || { echo "at-spi2-core: libatspi.so.0 lacks /usr/share/locale (system-locale-dir.patch)" >&2; exit 1; }
fi

cvc_rewrite_install_paths
