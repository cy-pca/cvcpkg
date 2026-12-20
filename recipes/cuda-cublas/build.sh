#!/usr/bin/env bash
# recipes/cuda-cublas/build.sh — lay out NVIDIA cuBLAS and cuBLASLt from
# NVIDIA's own redist archive on Linux.  Windows: build.ps1.
#
# Same contract as recipes/cuda-toolkit: `redistributable: false`, so this
# runs only on the machine installing the recipe (or into a fleet job's
# dependency prefix), never as a published bundle; the archive comes straight
# from developer.download.nvidia.com and is checked against redist.lock before
# it is unpacked; NVIDIA's files are copied, never edited.
#
# Layout:
#
#   cuda/include/cublas*.h        cublas.h, cublas_v2.h, cublas_api.h, cublasLt.h, cublasXt.h
#   lib/libcublas.so.12.9.1.4     + libcublas.so.12, libcublas.so (NVIDIA's own symlinks)
#   lib/libcublasLt.so.12.9.1.4   + libcublasLt.so.12, libcublasLt.so
#   share/licenses/cuda-cublas/EULA.txt
#
# The headers sit beside cuda-toolkit's in cuda/include, where
# find_package(CUDAToolkit) looks.  The shared libraries go to <prefix>/lib,
# not cuda/lib64: that is where the prefix's RUNPATHs ($ORIGIN/../lib from
# bin/, $ORIGIN from lib/) point, and CUDAToolkit's find_library falls back
# to <prefix>/lib through CMAKE_PREFIX_PATH.  NVIDIA's libraries carry
# RUNPATH $ORIGIN, so libcublas finds libcublasLt beside it.  Left out: the
# static archives (libcublas_static.a, libcublasLt_static.a), the link stubs,
# NVBLAS, the Fortran binding sources and NVIDIA's pkg-config file.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"
LOCK="${RECIPE_DIR}/redist.lock"
BASE="https://developer.download.nvidia.com/compute/cuda/redist"

die() { echo "cuda-cublas: $*" >&2; exit 1; }

case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) KEY="linux-x86_64" ;;
    *) die "no NVIDIA redist entries for $(uname -s)-$(uname -m) in redist.lock" ;;
esac

[ "$(awk -v k="${KEY}" '$1 == k' "${LOCK}" | wc -l)" -eq 1 ] \
    || die "expected one ${KEY} line in redist.lock"
read -r _plat comp ver sha path _name < <(awk -v k="${KEY}" '$1 == k' "${LOCK}")
[ "${comp}" = "libcublas" ] || die "redist.lock names ${comp}, not libcublas"
file="${path##*/}"

# Cached by sha256 beside cvcpkg's own source cache, as cuda-toolkit does
# (CVCPKG_SOURCE_CACHE_DIR; set it empty to disable).
if [ -n "${CVCPKG_SOURCE_CACHE_DIR+set}" ]; then
    CACHE="${CVCPKG_SOURCE_CACHE_DIR}"
else
    CACHE="${XDG_CACHE_HOME:-${HOME}/.cache}/cvcpkg/sources"
fi

# Retry every failure, including a reset connection, which curl's own
# --retry skips before curl 7.71 (see cuda-toolkit/build.sh).
FETCH_ATTEMPTS=5
fetch() {
    local url="$1" out="$2" attempt
    for attempt in $(seq 1 "${FETCH_ATTEMPTS}"); do
        if curl -fsSL --retry 3 --connect-timeout 30 -o "${out}" "${url}"; then
            return 0
        fi
        if [ "${attempt}" -lt "${FETCH_ATTEMPTS}" ]; then
            echo "cuda-cublas: download failed (attempt ${attempt} of ${FETCH_ATTEMPTS}); retrying in $((attempt * 5)) s" >&2
            sleep $((attempt * 5))
        fi
    done
    die "download failed after ${FETCH_ATTEMPTS} attempts: ${url}"
}

archive="${CACHE}/${sha}.tar.xz"
if [ -n "${CACHE}" ] && [ -f "${archive}" ] \
    && [ "$(sha256sum "${archive}" | awk '{print $1}')" = "${sha}" ]; then
    echo "cuda-cublas: ${comp} ${ver} (cached)"
else
    archive="${CVC_BUILD_DIR}/${file}"
    echo "cuda-cublas: downloading ${BASE}/${path}"
    fetch "${BASE}/${path}" "${archive}"
    actual="$(sha256sum "${archive}" | awk '{print $1}')"
    [ "${actual}" = "${sha}" ] || die "sha256 mismatch for ${file}: expected ${sha}, got ${actual}"
    if [ -n "${CACHE}" ]; then
        mkdir -p "${CACHE}"
        cp -f "${archive}" "${CACHE}/${sha}.tar.xz"
    fi
fi

EXTRACT="${CVC_BUILD_DIR}/redist"
rm -rf "${EXTRACT}"
mkdir -p "${EXTRACT}"
tar -xJf "${archive}" -C "${EXTRACT}"
top="${EXTRACT}/${file%.tar.xz}"
[ -d "${top}" ] || die "${file} did not unpack to ${top##*/}/"

mkdir -p "${CVC_INSTALL_DIR}/cuda/include" "${CVC_INSTALL_DIR}/lib" \
    "${CVC_INSTALL_DIR}/share/licenses/cuda-cublas"
for entry in "${top}"/* "${top}"/.[!.]*; do
    [ -e "${entry}" ] || [ -L "${entry}" ] || continue
    case "${entry##*/}" in
        include) cp -a "${entry}"/cublas*.h "${CVC_INSTALL_DIR}/cuda/include/" ;;
        lib)
            # The shared libraries and NVIDIA's symlinks to them, as they are.
            cp -a "${entry}"/libcublas.so "${entry}"/libcublas.so.* \
                  "${entry}"/libcublasLt.so "${entry}"/libcublasLt.so.* \
                  "${CVC_INSTALL_DIR}/lib/"
            ;;
        LICENSE) cp "${entry}" "${CVC_INSTALL_DIR}/share/licenses/cuda-cublas/EULA.txt" ;;
        # The Fortran binding sources, for building one's own; nothing links them.
        src) ;;
        # cublas-12.9.pc names /usr/local/cuda-12.9 (as cudart's do, which
        # cuda-toolkit leaves out for the same reason).
        pkg-config) ;;
        *) die "unexpected ${entry##*/} in ${file}; teach build.sh where it goes" ;;
    esac
done

MAJOR="${ver%%.*}"
for f in cuda/include/cublas_v2.h cuda/include/cublas_api.h cuda/include/cublasLt.h \
         "lib/libcublas.so.${MAJOR}" "lib/libcublasLt.so.${MAJOR}" lib/libcublas.so lib/libcublasLt.so \
         share/licenses/cuda-cublas/EULA.txt; do
    [ -e "${CVC_INSTALL_DIR}/${f}" ] || die "${f} missing from the staged tree"
done
echo "cuda-cublas: cuBLAS ${ver} staged under ${CVC_INSTALL_DIR}"
