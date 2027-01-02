#!/usr/bin/env bash
# recipes/glib/build.sh — build GLib on Linux and macOS with Meson.
#
# We build a lean GLib: no tests, no docs, no NLS, no introspection, no
# SELinux/libmount.  This is enough for GStreamer to link against
# glib/gobject/gio.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

# Our meson/ninja/pkg-config live in the prefix bin.  The build prefix comes
# first: its python3 (python313, with packaging-cp313) is what meson's
# `#!/usr/bin/env python3` runs on, and GLib's meson.build requires
# `packaging` in that interpreter (find_installation(modules: ['packaging'])).
export PATH="${CVC_BUILD_PREFIX:+${CVC_BUILD_PREFIX}/bin:}${CVC_DEPS_PREFIX}/bin:${PATH}"
export PKG_CONFIG_PATH="${CVC_DEPS_PREFIX}/lib/pkgconfig${PKG_CONFIG_PATH:+:${PKG_CONFIG_PATH}}"
export LD_LIBRARY_PATH="${CVC_DEPS_PREFIX}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"

# Embed $ORIGIN RPATH so glib's own libs (and consumers) resolve within
# whatever prefix they land in.
if [[ "${CVC_PLATFORM}" == "macos" ]]; then
    _rpath_flags="-Wl,-rpath,@loader_path"
else
    _rpath_flags="-Wl,-rpath,\$ORIGIN"
fi

_default_lib=shared
if [[ "${CVC_LINK:-shared}" == "static" ]]; then
    _default_lib=static
fi

cd "${CVC_SOURCE_DIR}"

# OpenBSD ships no iconv in libc, so GLib must link cvcpkg's GNU libiconv
# (staged by the iconv dep): put it on the compiler/linker search paths, where
# meson's iconv dependency finds it.  No-op where libc provides iconv and iconv
# is not a dep of this recipe.  (GLib 2.80 has no `iconv` option: the
# -Diconv=external this script used to pass failed meson with "Unknown
# options: iconv".)
#
# macOS has no gettext in libc either.  GLib always links a libintl, and when
# it finds none it builds its proxy-libintl subproject: a libintl.8.dylib with
# g_libintl_* symbols that the bundle never ships.  libglib then loaded whatever
# libintl.8.dylib the prefix held, and with gettext's real one there dyld
# aborted ("Symbol not found: _g_libintl_bind_textdomain_codeset", which broke
# qt6's rcc).  So macOS depends on cvcpkg's gettext, and meson must see it.
# c_link_args is set below, and meson then ignores LDFLAGS, so the -L goes there.
#
# The include goes in CPPFLAGS, which meson adds to C, C++ and Objective-C
# alike.  GLib enables C++, and meson runs dependency('intl')'s probes with the
# C++ compiler then; with the -I in CFLAGS (C only) clang++ could not find
# gettext's libintl.h, so meson fell back to proxy-libintl anyway.  glib cvc.3
# for macOS shipped proxy-libintl's libintl.8.dylib, which replaced gettext's in
# a shared prefix (gettext's msgfmt then died on _libintl_bindtextdomain).
_link_flags="${_rpath_flags}"
if [ -n "${CVC_DEPS_PREFIX:-}" ] && { [ -f "${CVC_DEPS_PREFIX}/include/iconv.h" ] ||
                                      [ -f "${CVC_DEPS_PREFIX}/include/libintl.h" ]; }; then
    export CPPFLAGS="-I${CVC_DEPS_PREFIX}/include ${CPPFLAGS:-}"
    export LDFLAGS="-L${CVC_DEPS_PREFIX}/lib ${LDFLAGS:-}"
    export LIBRARY_PATH="${CVC_DEPS_PREFIX}/lib${LIBRARY_PATH:+:${LIBRARY_PATH}}"
    _link_flags="-L${CVC_DEPS_PREFIX}/lib ${_rpath_flags}"
fi

# FreeBSD and OpenBSD have no getxattr(2) (FreeBSD's extended attributes are
# extattr_*), and GLib's xattr option defaults to on: on the OpenBSD builder
# meson stopped with "No getxattr implementation found in C library or
# libxattr".  GLib then simply has no xattr support in GFile.
#
# FreeBSD defines `environ` in the executable's startup code (crt1.o), not in
# libc.so, so libglib-2.0.so has to leave it undefined; meson's default
# b_lundef links shared libraries with --no-undefined and failed with
# "undefined symbol: environ" (gspawn.c, genviron.c).  FreeBSD's own
# devel/glib20 port builds with -Db_lundef=false for the same reason.
#
# OpenBSD has no libelf in base, and the libelf option defaults to auto, so
# gresource linked whatever meson found: glib cvc.5's bin/gresource NEEDed the
# builder's ports libelf.so.3.0 from /usr/local, which nothing declares.  It
# only loses listing and extracting resources embedded in ELF files.
_meson_extra=()
case "${CVC_PLATFORM}" in
    freebsd) _meson_extra+=(-Dxattr=false -Db_lundef=false) ;;
    openbsd) _meson_extra+=(-Dxattr=false -Dlibelf=disabled) ;;
esac

# On a failed setup, show meson's own log: the console says only that a
# dependency was not found, the log has the probe's compiler command and error.
_dump_meson_log() {
    local _log="${CVC_BUILD_DIR}/meson-logs/meson-log.txt"
    echo "----- meson-log.txt (${_log}) -----" >&2
    if [ -f "${_log}" ]; then tail -n 300 "${_log}" >&2; else echo "(no meson log)" >&2; fi
    echo "-----------------------------------" >&2
}

# No build directory may be compiled in: /tmp is world-writable, and cvc.6's
# libgio dlopened GIO modules from, and ran gio-launch-desktop out of, the
# job's /tmp/cvcpkg-builder/.../install.  State is the system's (GLib reads
# the D-Bus machine-id from localstatedir; it installs nothing in either dir),
# and the package's own modules, helper and data are found beside its
# libraries (relocatable-module-and-data-dirs.patch).
meson setup "${CVC_BUILD_DIR}" \
    --wrap-mode=nofallback \
    --prefix="${CVC_INSTALL_DIR}" \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --buildtype=release \
    --libdir=lib \
    --default-library="${_default_lib}" \
    --pkg-config-path="${CVC_DEPS_PREFIX}/lib/pkgconfig" \
    -Dc_link_args="${_link_flags}" \
    -Dcpp_link_args="${_link_flags}" \
    -Dtests=false \
    -Dglib_debug=disabled \
    -Dnls=disabled \
    -Dman-pages=disabled \
    -Dselinux=disabled \
    -Dlibmount=disabled \
    -Dintrospection=disabled \
    -Ddtrace=false \
    -Dsysprof=disabled \
    ${_meson_extra[@]+"${_meson_extra[@]}"} || { _dump_meson_log; exit 1; }

ninja -C "${CVC_BUILD_DIR}" -j "${CVC_JOBS}"
ninja -C "${CVC_BUILD_DIR}" install

# bin/gdbus-codegen finds its codegen package at bin/../share/glib-2.0 and,
# when that lookup fails (a symlinked gdbus-codegen), falls back to the build's
# datadir, which meson writes in: cvc.6 put
# /tmp/cvcpkg-builder/.../install/share/glib-2.0 on sys.path.  The fallback
# now resolves bin/../share/glib-2.0 from the script's real location, as
# build.ps1 does on Windows.
_codegen="${CVC_INSTALL_DIR}/bin/gdbus-codegen"
_hits=$(grep -c "^[[:space:]]*path = os\.path\.join('[^']*', 'glib-2\.0')" "${_codegen}" || true)
if [ "${_hits}" != 1 ]; then
    echo "glib: gdbus-codegen: expected one datadir fallback line, found ${_hits}" >&2
    exit 1
fi
sed -i.bak "s|^\([[:space:]]*\)path = os\.path\.join('[^']*', 'glib-2\.0')|\1path = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'share', 'glib-2.0')|" \
    "${_codegen}"
rm -f "${_codegen}.bak"

# Drop what names the build's install dir and cannot work from a bundle:
# - bin/glib-gettextize bakes it into prefix= and datadir=, and with
#   -Dnls=disabled the gettext files it copies (share/glib-2.0/gettext) are
#   never installed; build.ps1 drops it too.
# - share/gdb/auto-load/<install dir>/lib/*-gdb.py: gdb only finds these
#   under the library's build-time path, and they put
#   <install dir>/share/glib-2.0/gdb on gdb's sys.path.  The pretty printers
#   themselves stay in share/glib-2.0/gdb.
rm -f "${CVC_INSTALL_DIR}/bin/glib-gettextize"
rm -rf "${CVC_INSTALL_DIR}/share/gdb"

# GLib links the platform's libintl (libc's, or cvcpkg's gettext) and never
# ships one.  A libintl in the staged tree means meson built proxy-libintl,
# and that copy would replace gettext's in a shared prefix.
for _f in "${CVC_INSTALL_DIR}"/lib/libintl* "${CVC_INSTALL_DIR}"/include/libintl.h; do
    if [ -e "${_f}" ] || [ -L "${_f}" ]; then
        echo "glib: ${_f#"${CVC_INSTALL_DIR}"/} is staged: GLib built its own libintl" >&2
        exit 1
    fi
done

# NetBSD: g_get_num_processors() did not compile there (netbsd-cpu-set.patch).
# Check that the staged libglib loads and counts at least one processor.
if [[ "${CVC_PLATFORM}" == "netbsd" && "${_default_lib}" == "shared" ]]; then
    _t="${CVC_BUILD_DIR}/cvc-nprocs"
    printf '%s\n' '#include <glib.h>' '#include <stdio.h>' \
        'int main (void) { guint n = g_get_num_processors (); printf ("g_get_num_processors: %u\n", n); return n > 0 ? 0 : 1; }' \
        > "${_t}.c"
    "${CC:-cc}" -I"${CVC_INSTALL_DIR}/include/glib-2.0" -I"${CVC_INSTALL_DIR}/lib/glib-2.0/include" \
        "${_t}.c" -o "${_t}" -L"${CVC_INSTALL_DIR}/lib" -lglib-2.0 \
        -Wl,-rpath-link,"${CVC_DEPS_PREFIX}/lib"
    LD_LIBRARY_PATH="${CVC_INSTALL_DIR}/lib:${LD_LIBRARY_PATH:-}" "${_t}"
fi

# Make installed .pc/.cmake files relocatable.
cvc_rewrite_install_paths
