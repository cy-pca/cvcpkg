#!/usr/bin/env bash
# recipes/openssh/build.sh — build portable OpenSSH (client + server).
# Autotools (./configure) so cmake is not required.  A curated install (not
# `make install`) copies just the programs + sample configs into the prefix,
# avoiding `make install`'s host-key generation and privsep-dir creation,
# which need root and would pollute the host.  Host keys are generated
# per-machine at deploy time with ssh-keygen.
#
# No build or install directory is compiled in (build.sh fails if one is).
# The configuration is the system's, /etc/ssh (ssh_config, sshd_config, host
# keys, moduli), and the programs OpenSSH starts from its own package are found
# beside the running program (relocatable-helper-paths.patch; see the notes in
# recipe.yaml).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# Only the helper: this recipe has never taken a platform env script's toolchain.
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/../_common/rewrite-install-paths.sh"    # cvc_make_origin_rpath

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
: "${CVC_DEPS_PREFIX:=}"
: "${CVC_JOBS:=$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 4)}"

cd "${CVC_SOURCE_DIR}"

# configure compiles its directories into the programs.  cvc.2 gave it
# --prefix=${CVC_INSTALL_DIR} and --sysconfdir=${CVC_INSTALL_DIR}/etc/ssh, so
# every program named the builder's /tmp/cvcpkg-builder/... install directory:
# ssh read its ssh_config there, sshd its sshd_config and host keys, and sshd
# ran sshd-session from there -- a directory under /tmp that another local user
# could create.  Now the configuration is the system's /etc/ssh (root-owned, as
# on every distribution), and /usr only sets the fallback paths of the helpers
# (/usr/bin/ssh, /usr/libexec/*), which the patch replaces with the running
# program's own prefix on Linux.  Nothing is installed under /usr: the curated
# install below copies into CVC_INSTALL_DIR.
CONFIGURE_ARGS=(
    --prefix=/usr
    --libexecdir=/usr/libexec
    --sysconfdir=/etc/ssh
    --with-privsep-path=/var/empty       # runtime path; created at deploy time
    --with-privsep-user=sshd
    --without-rpath                       # no -R<deps>/lib (NetBSD's default): $ORIGIN only
    --without-pam                         # key-based auth only; avoids libpam dep
    --without-selinux
    --without-kerberos5                   # keep the dep graph minimal
    --disable-security-key                # no libfido2 dep
)

# Link against our openssl/zlib recipes when present, and embed an $ORIGIN
# RPATH so the programs find libcrypto/libssl/libz next to themselves in any
# relocated prefix (bin/, sbin/ and libexec/ are one level below <prefix>/lib).
# The flag goes through make (./configure copies LDFLAGS into the Makefile), so
# it is spelled for make: a bare `\$ORIGIN` linked every program with the RPATH
# "RIGIN/../lib:RIGIN" (openssh 10.4.1+cvc.1, all platforms).
if [[ -n "${CVC_DEPS_PREFIX}" && -d "${CVC_DEPS_PREFIX}/include/openssl" ]]; then
    CONFIGURE_ARGS+=(--with-ssl-dir="${CVC_DEPS_PREFIX}")
    export PKG_CONFIG_PATH="${CVC_DEPS_PREFIX}/lib/pkgconfig${PKG_CONFIG_PATH:+:${PKG_CONFIG_PATH}}"
    export LD_LIBRARY_PATH="${CVC_DEPS_PREFIX}/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
    _origin_rpath="$(cvc_make_origin_rpath ../lib .)"    # assigned alone so a missing helper stops the build
    export LDFLAGS="${LDFLAGS:-} ${_origin_rpath}"
fi
if [[ -n "${CVC_DEPS_PREFIX}" && -f "${CVC_DEPS_PREFIX}/include/zlib.h" ]]; then
    CONFIGURE_ARGS+=(--with-zlib="${CVC_DEPS_PREFIX}")
fi

./configure "${CONFIGURE_ARGS[@]}"

# The directories nothing may name: the install directory, the builder's work
# directory (the parent of install/, holding the source and build trees), and
# the fleet's build root.
_forbidden=()
for _d in "${CVC_INSTALL_DIR}" "${CVC_SOURCE_DIR}" "${CVC_BUILD_DIR:-}" /tmp/cvcpkg-builder; do
    _d="${_d%/}"
    if [[ -n "${_d}" ]]; then
        _forbidden+=(-e "${_d}")
    fi
done
if [[ "${CVC_INSTALL_DIR%/}" == */install ]]; then
    _forbidden+=(-e "$(dirname "${CVC_INSTALL_DIR%/}")")
fi

# Fail before compiling if configure took a build directory: the directories
# the Makefile compiles in (PATHS: SSHDIR and the helpers) and config.h's
# defines (the sshd user PATH, xauth).  The scan of the binaries below is the
# check that counts; this one does not depend on how the compiler stores a
# string.
if ! grep -q -x 'sysconfdir=/etc/ssh' Makefile; then
    echo "error: configure did not take --sysconfdir=/etc/ssh" >&2
    exit 1
fi
if { grep -E '^(prefix|exec_prefix|bindir|sbindir|libexecdir|sysconfdir|piddir|PRIVSEP_PATH|XAUTH_PATH)=' Makefile
     grep -E '^#define ' config.h; } | grep -F ${_forbidden[@]+"${_forbidden[@]}"}; then
    echo "error: configure compiles a build or install directory into openssh (above)" >&2
    exit 1
fi

make -j "${CVC_JOBS}"

# Curated install — client + server programs and sample configs.
mkdir -p "${CVC_INSTALL_DIR}/bin" "${CVC_INSTALL_DIR}/sbin" \
         "${CVC_INSTALL_DIR}/libexec" "${CVC_INSTALL_DIR}/etc/ssh"
for b in ssh scp sftp ssh-add ssh-agent ssh-keygen ssh-keyscan; do
    install -m 0755 "${b}" "${CVC_INSTALL_DIR}/bin/"
done
install -m 0755 sshd "${CVC_INSTALL_DIR}/sbin/"
for h in sshd-session sshd-auth sftp-server ssh-keysign ssh-pkcs11-helper; do
    [[ -x "${h}" ]] && install -m 0755 "${h}" "${CVC_INSTALL_DIR}/libexec/" || true
done
[[ -f ssh_config ]]  && install -m 0644 ssh_config  "${CVC_INSTALL_DIR}/etc/ssh/ssh_config.sample" || true
[[ -f sshd_config ]] && install -m 0644 sshd_config "${CVC_INSTALL_DIR}/etc/ssh/sshd_config.sample" || true
[[ -f moduli ]]      && install -m 0644 moduli      "${CVC_INSTALL_DIR}/etc/ssh/moduli" || true

# Fail here, not on a machine, if a build or install directory is compiled into
# anything installed (cvc.2 had the install directory in every program).
_leaks="$(find "${CVC_INSTALL_DIR}" -type f -exec grep -l -a -F ${_forbidden[@]+"${_forbidden[@]}"} {} + || true)"
if [[ -n "${_leaks}" ]]; then
    echo "error: these installed files name a build or install directory:" >&2
    echo "${_leaks}" >&2
    exit 1
fi
# ... and the configuration is /etc/ssh's.
grep -q -a -F '/etc/ssh/ssh_config' "${CVC_INSTALL_DIR}/bin/ssh" \
    || { echo "error: bin/ssh does not read /etc/ssh/ssh_config" >&2; exit 1; }
grep -q -a -F '/etc/ssh/sshd_config' "${CVC_INSTALL_DIR}/sbin/sshd" \
    || { echo "error: sbin/sshd does not read /etc/ssh/sshd_config" >&2; exit 1; }
# On Linux every program finds the others beside itself: the patch's lookup
# (cvc_path_beside_exe, in libssh.a's misc.o) reads /proc/self/exe, which
# upstream never does.
if [[ "${CVC_PLATFORM:-$(uname -s | tr '[:upper:]' '[:lower:]')}" == linux ]]; then
    for _p in "${CVC_INSTALL_DIR}"/bin/* "${CVC_INSTALL_DIR}"/sbin/* "${CVC_INSTALL_DIR}"/libexec/*; do
        if ! grep -q -a -F '/proc/self/exe' "${_p}"; then
            echo "error: ${_p#"${CVC_INSTALL_DIR}"/} does not resolve its helpers beside itself (relocatable-helper-paths.patch)" >&2
            exit 1
        fi
    done
fi
