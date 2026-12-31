#!/usr/bin/env bash
# recipes/mstflint/build.sh — build mstflint 4.38.1-1 (autotools) and keep
# mstlink, mstreg, mstconfig, mstflint and mstregdump.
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
# xz is a build dependency: xz_utils/ compiles against lzma.h, but none of the
# kept tools calls liblzma, so --as-needed drops it from the link on every
# builder (Ubuntu's gcc does that by default, Debian's does not).  Its xz
# program compresses mstregdump's databases.
_build_prefix="${CVC_BUILD_PREFIX:-${CVC_DEPS_PREFIX}}"
export CPPFLAGS="-I${CVC_DEPS_PREFIX}/include -I${_build_prefix}/include${CPPFLAGS:+ ${CPPFLAGS}}"
_origin_rpath="$(cvc_make_origin_rpath ../lib)"    # assigned alone so a missing helper stops the build
export LDFLAGS="-Wl,--as-needed -L${CVC_DEPS_PREFIX}/lib ${_origin_rpath}${LDFLAGS:+ ${LDFLAGS}}"

cd "${CVC_SOURCE_DIR}"
# mstconfig reads its parameter databases with the prefix's sqlite (a runtime
# dependency), never the copy in ext_libs/: mstconfig-sqlite-header.patch
# includes <sqlite3.h>, and the copy is removed so nothing can build against
# it.
rm -f ext_libs/sqlite/sqlite3.c ext_libs/sqlite/sqlite3.h
# --enable-adb-generic-tools builds mstlink and mstreg; mstconfig, mstflint and
# mstregdump are always built.  The rest is off: none of it is needed by those
# five, and inband/rdmem would need rdma-core, dc zlib, openssl/cs/fw-mgr/dpa/
# pldm-pkg-gen/remote openssl, curl, lzma or libxml2.  The iniparser and
# muparser ac_cv_* values keep the copies in ext_libs/ instead of a host
# library; the sqlite one names the prefix's libsqlite3.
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
    ac_cv_search_sqlite3_initialize=-lsqlite3
make -j "${CVC_JOBS}"
make install

# Keep the five tools, the databases they read (the PRM databases, mstconfig's
# mlxconfig_dbs/ and mstregdump's compressed CSVs) and their man pages.  The
# other tools are Python scripts behind wrappers that name the build prefix,
# or are not needed here.
_tools=(mstlink mstreg mstconfig mstflint mstregdump)
_share="${CVC_INSTALL_DIR}/share/mstflint"
_csvs=(mstdump/mstdump_dbs/*.csv)
_xz=("${_share}"/*.csv.xz)
if [[ ! -e "${_xz[0]}" || "${#_xz[@]}" -ne "${#_csvs[@]}" ]]; then
    echo "error: ${#_csvs[@]} mstregdump databases in the source, but $([[ -e "${_xz[0]}" ]] && echo "${#_xz[@]}" || echo 0) compressed ones installed" >&2
    exit 1
fi
_keep="${CVC_BUILD_DIR}/mstflint-keep"
rm -rf "${_keep}"
mkdir -p "${_keep}/bin" "${_keep}/share/mstflint" "${_keep}/share/man/man1"
for _t in "${_tools[@]}"; do
    cp -p "${CVC_INSTALL_DIR}/bin/${_t}" "${_keep}/bin/"
    if [[ -f "${CVC_INSTALL_DIR}/share/man/man1/${_t}.1" ]]; then
        cp -p "${CVC_INSTALL_DIR}/share/man/man1/${_t}.1" "${_keep}/share/man/man1/"
    fi
done
cp -Rp "${_share}/prm_dbs" "${_share}/mlxconfig_dbs" "${_keep}/share/mstflint/"
cp -p "${_xz[@]}" "${_keep}/share/mstflint/"
find "${CVC_INSTALL_DIR}" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
cp -Rp "${_keep}/." "${CVC_INSTALL_DIR}/"
rm -rf "${_keep}"

# Upstream builds every tool with -g (-g -O2, configure's default, in both configs).
# Release strips that debug information, most of each binary, and keeps the symbol
# table, so a backtrace still names functions; Debug keeps it, for gdb.  Fail here if
# the config's binaries came out otherwise.
case "${CVC_BUILD_TYPE:-Release}" in
    [Dd]ebug) _debug=1 ;;
    *)        _debug=0 ;;
esac
for _t in "${_tools[@]}"; do
    _b="${CVC_INSTALL_DIR}/bin/${_t}"
    (( _debug )) || "${STRIP:-strip}" --strip-debug "${_b}"
    if readelf -S "${_b}" | grep -q '\.debug_info'; then _has=1; else _has=0; fi
    if (( _has != _debug )); then
        echo "error: bin/${_t} $( (( _has )) && echo has || echo lacks) debug information in a ${CVC_BUILD_TYPE:-Release} build" >&2
        exit 1
    fi
done

# Fail here, not on a node, if a patch did not take: each tool that reads databases
# must look for them beside itself.  mstlink and mstreg read the PRM databases
# (relocatable-prm-db-path.patch), mstconfig mlxconfig_dbs/ and mstregdump the CSVs
# (relocatable-mstconfig-mstregdump-db-path.patch); each patch's lookup leaves its own
# string in the binary.  mstflint reads none, and must not name the folder at all.
for _t in mstlink:/../share/mstflint mstreg:/../share/mstflint \
          mstconfig:/../share/mstflint/mlxconfig_dbs 'mstregdump:%s/../share/mstflint/'; do
    if ! grep -q -a -F -- "${_t#*:}" "${CVC_INSTALL_DIR}/bin/${_t%%:*}"; then
        echo "error: bin/${_t%%:*} does not resolve its databases from its own prefix" >&2
        exit 1
    fi
done
if grep -q -a -F 'share/mstflint' "${CVC_INSTALL_DIR}/bin/mstflint"; then
    echo "error: bin/mstflint names share/mstflint; relocate that path as for the others" >&2
    exit 1
fi
