#!/usr/bin/env bash
# recipes/openssl/build.sh — build OpenSSL from source.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

cd "${CVC_SOURCE_DIR}"

case "${CVC_PLATFORM}" in
    macos)
        TARGET="darwin64-arm64-cc"
        [[ "$(uname -m)" == "x86_64" ]] && TARGET="darwin64-x86_64-cc"
        ;;
    freebsd)
        TARGET="BSD-x86_64"
        [[ "$(uname -m)" == "aarch64" ]] && TARGET="BSD-aarch64"
        ;;
    openbsd)
        # openssl 3.x has no "OpenBSD-*" target (Configure only knows the
        # generic BSD-* family); the old OpenBSD-x86_64 value made Configure
        # dump its usage and exit 1, so this never built. Use the valid
        # BSD-x86_64 target. The build runs under clang, which links libc into
        # shared objects on OpenBSD, satisfying its default -zdefs/--no-undefined
        # (the concern in the previous comment); if a shared link ever reports
        # undefined libc symbols, add `-lc` to the Configure line below.
        TARGET="BSD-x86_64"
        [[ "$(uname -m)" == "aarch64" ]] && TARGET="BSD-aarch64"
        ;;
    netbsd)
        TARGET="BSD-x86_64"
        [[ "$(uname -m)" == "aarch64" ]] && TARGET="BSD-aarch64"
        ;;
    haiku)
        # OpenSSL ships a native Haiku target (gcc, ELF). Falling through to the
        # linux-x86_64 default misconfigures OS-specific bits, so name it here.
        TARGET="haiku-x86_64"
        ;;
    *)
        TARGET="linux-x86_64"
        [[ "$(uname -m)" == "aarch64" ]] && TARGET="linux-aarch64"
        ;;
esac

OPENSSL_OPTS=()
if [[ "${CVC_LINK}" == "static" ]]; then
    OPENSSL_OPTS+=(no-shared)
else
    OPENSSL_OPTS+=(shared)
fi

# OpenBSD: don't build openssl's optional loadable modules. Its linker enforces
# -zdefs (no undefined symbols) even for loadable .so, but the engine/provider
# modules (padlock, ossltest, loader_attic, legacy) don't pull in libc, so they
# fail to link with undefined libc symbols (__sF, fprintf, memcpy, ...). The
# core libcrypto/libssl link fine; the consumer chain here (curl -> cmake ->
# the CMake-built codecs -> imagemagick) needs neither dynamic engines nor the
# legacy provider. Build engines into libcrypto and drop the legacy provider.
if [[ "${CVC_PLATFORM}" == "openbsd" ]]; then
    OPENSSL_OPTS+=(no-dynamic-engine no-legacy)
fi

# NetBSD: give every object its run path at LINK time. The post-install
# patchelf below (linux, freebsd) is not an option here: NetBSD's ld.elf_so
# refuses objects patchelf has grown (a third PT_LOAD; see recipes/curl). GNU ld
# reads LD_RUN_PATH whenever a link has no -rpath of its own, so drop
# env-netbsd.sh's -Wl,-R/usr/pkg/lib -- it made +cvc.6 search pkgsrc first and
# load pkgsrc's libssl.so.3 wherever one is installed. One string serves every
# object: bin/openssl reaches lib/ via $ORIGIN/../lib, the libraries via
# $ORIGIN, the engines-3/ and ossl-modules/ plugins via $ORIGIN/.. . It is also
# a fixed point of cvcpkg's packager rewrite (it keeps $ORIGIN first and every
# $ORIGIN-relative entry), so that rewrite never grows it.
if [[ "${CVC_PLATFORM}" == "netbsd" && "${CVC_LINK}" != "static" ]]; then
    LDFLAGS="${LDFLAGS//-Wl,-R\/usr\/pkg\/lib/}"
    export LDFLAGS
    export LD_RUN_PATH='$ORIGIN:$ORIGIN/../lib:$ORIGIN/..'
fi

# --openssldir must point to the HOST system's CA certificate tree, not the
# install prefix.  If it pointed into $CVC_INSTALL_DIR/etc/ssl, any process
# that loads our libssl via LD_LIBRARY_PATH (e.g. Python, curl) would look
# for CA certs at that path — which ships no certs — and TLS verification
# would fail.  Linux, macOS, FreeBSD and OpenBSD keep it in /etc/ssl
# (certs/ or cert.pem); NetBSD keeps it in /etc/openssl (certs/, from certctl)
# and has no /etc/ssl at all.  Windows uses the OS certificate store so its
# path is handled separately.
OPENSSLDIR=/etc/ssl
[[ "${CVC_PLATFORM}" == "netbsd" ]] && OPENSSLDIR=/etc/openssl
./Configure "${TARGET}" \
    --prefix="${CVC_INSTALL_DIR}" \
    --libdir=lib \
    --openssldir="${OPENSSLDIR}" \
    ${OPENSSL_OPTS[@]+"${OPENSSL_OPTS[@]}"} \
    no-tests

# MODULESDIR and ENGINESDIR are compiled into libcrypto as the fallback for the
# directories beside it (modules-dir-beside-libcrypto.patch), and as the only
# ones a static libcrypto knows.  Left to Configure they are
# ${CVC_INSTALL_DIR}/lib/{ossl-modules,engines-3}: this job's
# /tmp/cvcpkg-builder/... tree, which any local user can create and fill with
# a provider every consumer of a static libcrypto would load.  Compile in the
# system's root-owned directories instead.  They are only passed to the build:
# install_sw, without them, still installs into ${CVC_INSTALL_DIR}/lib.
make -j "${CVC_JOBS}" MODULESDIR=/usr/lib/ossl-modules ENGINESDIR=/usr/lib/engines-3
# install_sw = libraries, headers, binaries only; no ssl dirs / no cert stubs.
# We deliberately omit install_ssldirs: we are not providing CA certificates
# and do not want to create or own /etc/ssl entries.
make install_sw

# c_rehash puts "$prefix/bin" first on PATH and runs the openssl it finds
# there.  $prefix was ${CVC_INSTALL_DIR}, so on every machine c_rehash (often
# run as root over a CA directory) ran /tmp/cvcpkg-builder/.../bin/openssl if
# anyone had created it.  Find the prefix from the script's own location, as
# build.ps1 does for c_rehash.pl.
_rehash="${CVC_INSTALL_DIR}/bin/c_rehash"
if [[ "$(grep -c '^my \$prefix = "[^"]*";$' "${_rehash}")" != 1 ]]; then
    echo "openssl build.sh: bin/c_rehash does not have exactly one 'my \$prefix = \"...\";' line" >&2
    exit 1
fi
sed -i.bak 's|^my \$prefix = "[^"]*";$|use FindBin (); my $prefix = "$FindBin::RealBin/..";|' "${_rehash}"
rm -f "${_rehash}.bak"
unset _rehash

# Linux and FreeBSD run paths. Configure links nothing with an RPATH:
# bin/openssl would load the HOST's libssl.so.3/libcrypto.so.3 (any distro with
# OpenSSL 3 has them) instead of the ones beside it, and the engines-3/ and
# ossl-modules/ plugins would only search their own directory for libcrypto.
# Set them with patchelf after the fact rather than through Configure's LDFLAGS,
# which every object shares: the executable needs $ORIGIN/../lib, the plugins
# $ORIGIN/.., the libraries $ORIGIN. (cvcpkg's packager prepends $ORIGIN to
# lib/**/*.so* and keeps $ORIGIN-relative entries, so the plugins end up
# $ORIGIN:$ORIGIN/..) NetBSD got its run path at link time, above.
if [[ ( "${CVC_PLATFORM}" == "linux" || "${CVC_PLATFORM}" == "freebsd" ) && "${CVC_LINK}" != "static" ]]; then
    patchelf --set-rpath '$ORIGIN/../lib' "${CVC_INSTALL_DIR}/bin/openssl"
    for _lib in "${CVC_INSTALL_DIR}"/lib/libssl.so.* "${CVC_INSTALL_DIR}"/lib/libcrypto.so.*; do
        if [[ -f "${_lib}" && ! -L "${_lib}" ]]; then
            patchelf --set-rpath '$ORIGIN' "${_lib}"
        fi
    done
    for _mod in "${CVC_INSTALL_DIR}"/lib/engines-3/*.so "${CVC_INSTALL_DIR}"/lib/ossl-modules/*.so; do
        if [[ -f "${_mod}" ]]; then
            patchelf --set-rpath '$ORIGIN/..' "${_mod}"
        fi
    done
fi

# The installed openssl must resolve both libraries from this tree, not from
# the host, with no LD_LIBRARY_PATH to help it. ldd prints
# "libssl.so.3 => /path (0x...)" on linux and FreeBSD, "-lssl.3 => /path" on
# NetBSD: take the path after "=>" that ends in the library's name.
case "${CVC_PLATFORM}" in
    linux|freebsd|netbsd)
        if [[ "${CVC_LINK}" != "static" ]]; then
            _ldd=$(unset LD_LIBRARY_PATH; ldd "${CVC_INSTALL_DIR}/bin/openssl")
            echo "${_ldd}"
            _inst=$(cd "${CVC_INSTALL_DIR}" && pwd -P)
            for _so in libssl.so.3 libcrypto.so.3; do
                _at=$(awk -v n="/${_so}" '{ for (i = 1; i < NF; i++) if ($i == "=>" && substr($(i + 1), length($(i + 1)) - length(n) + 1) == n) { print $(i + 1); exit } }' <<<"${_ldd}")
                _real=""
                if [[ -n "${_at}" && -e "${_at}" ]]; then
                    _real="$(cd "$(dirname "${_at}")" && pwd -P)/${_so}"
                fi
                if [[ "${_real}" != "${_inst}"/* ]]; then
                    echo "openssl build.sh: bin/openssl loads ${_so} from '${_at:-nowhere}', not ${CVC_INSTALL_DIR}" >&2
                    exit 1
                fi
            done
        fi
        ;;
esac

# Providers and engines load from beside the running libcrypto
# (modules-dir-beside-libcrypto.patch), not from the compiled-in
# ${CVC_INSTALL_DIR}/lib/..., which is this job's temporary install dir.  Here
# the two are the same path, so check from a copy of the tree elsewhere, the
# way an installed prefix runs: `openssl version -m -e` must name the copy's
# directories, the legacy provider must load from the copy with no
# OPENSSL_MODULES set, and OPENSSL_MODULES must still win.  macOS's install
# names are absolute until cvcpkg's packager rewrites them, so there
# DYLD_LIBRARY_PATH makes the copy load its own libcrypto.  Not on Haiku
# (bin/openssl has no run path there; the patch is applied but unchecked) or
# OpenBSD (no loadable modules, above).
case "${CVC_PLATFORM}" in
    linux|freebsd|netbsd|macos)
        if [[ "${CVC_LINK}" != "static" ]]; then
            _copy="$(mktemp -d "${TMPDIR:-/tmp}/openssl-moved.XXXXXX")"
            _copy="$(cd "${_copy}" && pwd -P)"
            _m="${_copy}/prefix"
            mkdir -p "${_m}"
            cp -pR "${CVC_INSTALL_DIR}/bin" "${CVC_INSTALL_DIR}/lib" "${_m}/"
            # The copy's openssl with the build's library paths and OpenSSL's
            # own variables cleared (OPENSSL_MODULES=$_override if set), and
            # no host openssl.cnf.
            _moved_openssl() (
                unset LD_LIBRARY_PATH DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH \
                    OPENSSL_MODULES OPENSSL_ENGINES
                [[ "${CVC_PLATFORM}" == "macos" ]] && export DYLD_LIBRARY_PATH="${_m}/lib"
                [[ -n "${_override:-}" ]] && export OPENSSL_MODULES="${_override}"
                export OPENSSL_CONF=/dev/null
                exec "${_m}/bin/openssl" "$@"
            )
            _fail() { echo "openssl build.sh: $*" >&2; exit 1; }
            _dirs="$(_moved_openssl version -m -e)"
            echo "${_dirs}"
            grep -qxF "MODULESDIR: \"${_m}/lib/ossl-modules\"" <<<"${_dirs}" \
                || _fail "a copy of the install tree reports '$(grep MODULESDIR <<<"${_dirs}")', not ${_m}/lib/ossl-modules"
            if [[ -d "${_m}/lib/engines-3" ]]; then
                grep -qxF "ENGINESDIR: \"${_m}/lib/engines-3\"" <<<"${_dirs}" \
                    || _fail "a copy of the install tree reports '$(grep ENGINESDIR <<<"${_dirs}")', not ${_m}/lib/engines-3"
            fi
            # MD4 is only in the legacy provider; MD4("abc") is from RFC 1320.
            _md4="$(printf abc | _moved_openssl dgst -provider legacy -md4)" \
                || _fail "the legacy provider does not load from a copy of the install tree"
            echo "${_md4}"
            [[ "${_md4}" == *a448017aaf21d8525fc10ae87aa6729d* ]] || _fail "MD4 from the legacy provider gave '${_md4}'"
            if _override="${_copy}/none" _moved_openssl list -providers -provider legacy >/dev/null 2>&1; then
                _fail "OPENSSL_MODULES no longer overrides the directory beside libcrypto"
            fi
            rm -rf "${_copy}"
            unset -f _moved_openssl _fail
        fi
        ;;
esac

# Ensure installed .pc/.cmake files are relocatable.
cvc_rewrite_install_paths

# libcrypto's module and engine dirs and c_rehash's prefix named this job's
# install dir (above); fail here if one still does.  The pack gate checks every
# file.  (Not libcrypto as a whole: a macOS dylib's install name is the install
# dir until cvcpkg's packager rewrites it.)
if grep -l -F "${CVC_INSTALL_DIR}" "${CVC_INSTALL_DIR}/bin/c_rehash" \
    || grep -l -a -F -e "${CVC_INSTALL_DIR}/lib/ossl-modules" -e "${CVC_INSTALL_DIR}/lib/engines-3" \
        "${CVC_INSTALL_DIR}"/lib/libcrypto.*; then
    echo "openssl build.sh: the files above still name ${CVC_INSTALL_DIR}" >&2
    exit 1
fi
