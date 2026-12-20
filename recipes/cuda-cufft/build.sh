#!/usr/bin/env bash
# recipes/cuda-cufft/build.sh — lay out NVIDIA cuFFT from NVIDIA's own redist
# archive on Linux.  Windows: build.ps1.
#
# Same contract as recipes/cuda-cublas: `redistributable: false`, so this
# runs only on the machine installing the recipe (or into a fleet job's
# dependency prefix), never as a published bundle; the archive comes straight
# from developer.download.nvidia.com and is checked against redist.lock before
# it is unpacked; NVIDIA's files are copied, never edited.
#
# Layout:
#
#   cuda/include/cufft.h, cufftXt.h, cudalibxt.h
#   lib/libcufft.so.11.4.1.4      + libcufft.so.11, libcufft.so (NVIDIA's own symlinks)
#   share/licenses/cuda-cufft/EULA.txt
#
# As in cuda-cublas, the headers sit beside cuda-toolkit's in cuda/include,
# where find_package(CUDAToolkit) looks, and the shared library goes to
# <prefix>/lib, where the prefix's RUNPATHs point.  Left out: the static
# archives (libcufft_static*.a, 0.6 GiB), the link stubs, cuFFTW (the FFTW3
# interface: cufftw.h, libcufftw*) and NVIDIA's pkg-config files.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"
LOCK="${RECIPE_DIR}/redist.lock"
BASE="https://developer.download.nvidia.com/compute/cuda/redist"

die() { echo "cuda-cufft: $*" >&2; exit 1; }

case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) KEY="linux-x86_64" ;;
    *) die "no NVIDIA redist entries for $(uname -s)-$(uname -m) in redist.lock" ;;
esac

[ "$(awk -v k="${KEY}" '$1 == k' "${LOCK}" | wc -l)" -eq 1 ] \
    || die "expected one ${KEY} line in redist.lock"
read -r _plat comp ver sha path _name < <(awk -v k="${KEY}" '$1 == k' "${LOCK}")
[ "${comp}" = "libcufft" ] || die "redist.lock names ${comp}, not libcufft"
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
            echo "cuda-cufft: download failed (attempt ${attempt} of ${FETCH_ATTEMPTS}); retrying in $((attempt * 5)) s" >&2
            sleep $((attempt * 5))
        fi
    done
    die "download failed after ${FETCH_ATTEMPTS} attempts: ${url}"
}

archive="${CACHE}/${sha}.tar.xz"
if [ -n "${CACHE}" ] && [ -f "${archive}" ] \
    && [ "$(sha256sum "${archive}" | awk '{print $1}')" = "${sha}" ]; then
    echo "cuda-cufft: ${comp} ${ver} (cached)"
else
    archive="${CVC_BUILD_DIR}/${file}"
    echo "cuda-cufft: downloading ${BASE}/${path}"
    fetch "${BASE}/${path}" "${archive}"
    actual="$(sha256sum "${archive}" | awk '{print $1}')"
    [ "${actual}" = "${sha}" ] || die "sha256 mismatch for ${file}: expected ${sha}, got ${actual}"
    if [ -n "${CACHE}" ]; then
        mkdir -p "${CACHE}"
        cp -f "${archive}" "${CACHE}/${sha}.tar.xz"
    fi
fi

# Unpack only what is installed: the static archives alone are 0.6 GiB.
top="${file%.tar.xz}"
EXTRACT="${CVC_BUILD_DIR}/redist"
rm -rf "${EXTRACT}"
mkdir -p "${EXTRACT}"
tar -xJf "${archive}" -C "${EXTRACT}" \
    "${top}/LICENSE" "${top}/include" \
    "${top}/lib/libcufft.so" "${top}/lib/libcufft.so.${ver%%.*}" "${top}/lib/libcufft.so.${ver}"
[ -d "${EXTRACT}/${top}" ] || die "${file} did not unpack to ${top}/"
top="${EXTRACT}/${top}"

mkdir -p "${CVC_INSTALL_DIR}/cuda/include" "${CVC_INSTALL_DIR}/lib" \
    "${CVC_INSTALL_DIR}/share/licenses/cuda-cufft"
for h in cufft.h cufftXt.h cudalibxt.h; do
    [ -f "${top}/include/${h}" ] || die "${h} missing from ${file}"
    cp -a "${top}/include/${h}" "${CVC_INSTALL_DIR}/cuda/include/"
done
# The shared library and NVIDIA's symlinks to it, as they are.
cp -a "${top}"/lib/libcufft.so "${top}"/lib/libcufft.so.* "${CVC_INSTALL_DIR}/lib/"
cp "${top}/LICENSE" "${CVC_INSTALL_DIR}/share/licenses/cuda-cufft/EULA.txt"

MAJOR="${ver%%.*}"
for f in cuda/include/cufft.h cuda/include/cufftXt.h cuda/include/cudalibxt.h \
         "lib/libcufft.so.${MAJOR}" lib/libcufft.so share/licenses/cuda-cufft/EULA.txt; do
    [ -e "${CVC_INSTALL_DIR}/${f}" ] || die "${f} missing from the staged tree"
done
echo "cuda-cufft: cuFFT ${ver} staged under ${CVC_INSTALL_DIR}"
