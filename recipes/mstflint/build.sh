#!/usr/bin/env bash
# recipes/mstflint/build.sh — build mstflint 4.38.1-1 (autotools) and keep
# mstlink and mstreg.
#
# The release tarball ships a generated ./configure, so no autoreconf is
# needed.  Every optional feature is set explicitly: configure otherwise reads
# the build host (ofed_info, rdma-core's package version) and links a system
# sqlite3/muparser/iniparser when it finds one.  See the notes in recipe.yaml.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1090
source "${SCRIPT_DIR}/../_common/env-${CVC_PLATFORM}.sh"

export PATH="${CVC_DEPS_PREFIX}/bin${CVC_BUILD_PREFIX:+:${CVC_BUILD_PREFIX}/bin}:${PATH}"
export PKG_CONFIG_PATH="${CVC_DEPS_PREFIX}/lib/pkgconfig:${CVC_DEPS_PREFIX}/share/pkgconfig${CVC_BUILD_PREFIX:+:${CVC_BUILD_PREFIX}/lib/pkgconfig:${CVC_BUILD_PREFIX}/share/pkgconfig}${PKG_CONFIG_PATH:+:${PKG_CONFIG_PATH}}"
# xz is a build dependency: xz_utils/ compiles against lzma.h, but nothing in
# mstlink or mstreg calls liblzma, so --as-needed drops it from the link on
# every builder (Ubuntu's gcc does that by default, Debian's does not).
_build_prefix="${CVC_BUILD_PREFIX:-${CVC_DEPS_PREFIX}}"
export CPPFLAGS="-I${CVC_DEPS_PREFIX}/include -I${_build_prefix}/include${CPPFLAGS:+ ${CPPFLAGS}}"
_origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
export LDFLAGS="-Wl,--as-needed -L${CVC_DEPS_PREFIX}/lib ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

cd "${CVC_SOURCE_DIR}"
# --enable-adb-generic-tools builds mstlink and mstreg.  The rest is off: none
# of it is needed by those two, and inband/rdmem would need rdma-core, dc zlib,
# openssl/cs/fw-mgr/dpa/pldm-pkg-gen/remote openssl, curl, lzma or libxml2.
# The ac_cv_* values keep the copies in ext_libs/ instead of a host library.
./configure --prefix="${CVC_INSTALL_DIR}" \
    --disable-dependency-tracking \
    --enable-adb-generic-tools \
    --disable-inband \
    --disable-rdmem \
    --disable-cables \
    --disable-openssl \
    --disable-cs \
    --disable-dc \
    --disable-fw-mgr \
    --disable-dpa \
    --disable-pldm-pkg-gen \
    --disable-nvml \
    --disable-vfio \
    --disable-i2c \
    --disable-mstflint-sdk \
    --disable-remote \
    --disable-nvfwreset \
    --without-ibdump \
    --without-ldsoconfdir \
    --with-expat="${CVC_DEPS_PREFIX}" \
    --with-liblzma="${_build_prefix}" \
    ac_cv_header_iniparser_h=no \
    ac_cv_search_mupCreateVar=no \
    ac_cv_search_sqlite3_initialize=no
make -j "${CVC_JOBS}"
make install

# Keep mstlink, mstreg, the PRM databases they read and their man pages.  The
# other tools read compiled-in data paths this recipe does not relocate, or are
# Python scripts behind wrappers that name the build prefix.
_keep="${CVC_BUILD_DIR}/mstflint-keep"
rm -rf "${_keep}"
mkdir -p "${_keep}/bin" "${_keep}/share/mstflint" "${_keep}/share/man/man1"
cp -p "${CVC_INSTALL_DIR}/bin/mstlink" "${CVC_INSTALL_DIR}/bin/mstreg" "${_keep}/bin/"
cp -Rp "${CVC_INSTALL_DIR}/share/mstflint/prm_dbs" "${_keep}/share/mstflint/"
for _m in mstlink mstreg; do
    if [[ -f "${CVC_INSTALL_DIR}/share/man/man1/${_m}.1" ]]; then
        cp -p "${CVC_INSTALL_DIR}/share/man/man1/${_m}.1" "${_keep}/share/man/man1/"
    fi
done
find "${CVC_INSTALL_DIR}" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
cp -Rp "${_keep}/." "${CVC_INSTALL_DIR}/"
rm -rf "${_keep}"

# Fail here, not on a node, if the patch did not take: the binaries must look
# for the databases beside themselves.
for _b in mstlink mstreg; do
    if ! grep -q -a '/../share/mstflint' "${CVC_INSTALL_DIR}/bin/${_b}"; then
        echo "error: bin/${_b} does not resolve its PRM databases from its own prefix" >&2
        exit 1
    fi
done
