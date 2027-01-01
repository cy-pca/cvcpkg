#!/usr/bin/env bash
# recipes/krb5/build.sh — build MIT Kerberos 5 client libraries on Unix.
#
# The configure script lives in src/ inside the tarball.  We build
# only what we need (client libs) and install to CVC_INSTALL_DIR.
# The KDC server tools are also built as a side-effect of `make` but
# only the library artifacts are captured by package.files.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

export PATH="${CVC_DEPS_PREFIX}/bin:${PATH}"

# cvcpkg's bison bakes its own build-time prefix in as the location of its
# m4 skeletons and of m4; point it at the relocated copies (as mariadb-server,
# mesa and gstreamer do), never at the host's.
for _root in "${CVC_BUILD_PREFIX:-}" "${CVC_DEPS_PREFIX:-}"; do
    [[ -n "${_root}" ]] || continue
    if [[ -d "${_root}/share/bison" && -z "${BISON_PKGDATADIR:-}" ]]; then
        export BISON_PKGDATADIR="${_root}/share/bison"
    fi
    if [[ -x "${_root}/bin/m4" && -z "${M4:-}" ]]; then
        export M4="${_root}/bin/m4"
    fi
done
unset _root

# No PKINIT on OpenBSD: its OpenSSL backend builds against the system libcrypto,
# which there is LibreSSL, and that lacks the OpenSSL 3 API it uses
# (EVP_PKEY_DHX, EVP_PKEY_param_check, d2i_DHxparams; populate 2026-10-19).
# The plugin is not part of package.files on any platform.
_extra=()
if [ "$(uname -s)" = OpenBSD ]; then _extra+=(--disable-pkinit); fi

# krb5 ships its configure inside the src/ subdirectory.
cd "${CVC_SOURCE_DIR}/src"

# No build directory may be compiled in: /tmp is world-writable, and cvc.3's
# programs read krb5.conf (merged with /etc/krb5.conf), kdc.conf, kadm5.acl and
# /etc/gss/mech's modules, and loaded plugins, from the job's
# /tmp/cvcpkg-builder/.../install.  Configuration and state are the system's
# (root-owned), and the package's own plugins, GSS modules and helpers are
# found beside its libraries (relocatable-plugin-and-helper-dirs.patch).
# make install writes nothing under these three.
./configure \
    ${_extra[@]+"${_extra[@]}"} \
    --prefix="${CVC_INSTALL_DIR}" \
    --sysconfdir=/etc \
    --localstatedir=/var \
    --runstatedir=/run \
    --enable-shared \
    --disable-static \
    --disable-dependency-tracking \
    --without-ldap \
    --without-tcl \
    --without-readline \
    --without-system-verto \
    --disable-nls

make -j "${CVC_JOBS}"
make install

# compile_et reads its awk scripts from share/et: find them beside the script.
sed -i.bak 's|^DIR=.*$|DIR="$(cd "$(dirname "$0")/../share/et" \&\& pwd)"|' \
    "${CVC_INSTALL_DIR}/bin/compile_et"
rm -f "${CVC_INSTALL_DIR}/bin/compile_et.bak"

# Ensure installed .pc/.cmake files are relocatable.  Without this the
# krb5*.pc files kept the builder's temporary install dir as prefix=, so a
# consumer that finds GSSAPI through pkg-config (libpq) got a dead -I path.
cvc_rewrite_install_paths
