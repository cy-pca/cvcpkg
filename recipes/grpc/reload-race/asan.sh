#!/usr/bin/env bash
# recipes/grpc/reload-race/asan.sh: build libgrpc from this recipe's source and
# patches under AddressSanitizer, then run main.cc against it.
#
#   asan.sh DEPS_PREFIX WORKDIR [--without-fix] [reload-race args...]
#
# DEPS_PREFIX holds grpc's other deps and the build tools, as from
#   cvcpkg install protobuf openssl c-ares re2 zlib cmake ninja --prefix DEPS_PREFIX
# Abseil is built here too, from the abseil recipe's source, with ASan: its
# swisstables change layout under ASan, so an ASan libgrpc on cvcpkg's abseil
# crashes in raw_hash_set at grpc_init. While libgrpc builds, DEPS_PREFIX's
# include/upb is moved aside (as build.sh does), so give each concurrent run a
# DEPS_PREFIX of its own.
# WORKDIR gets the tarballs (checked against the recipes' sha256), the patched
# trees, the builds and the test binary; a second run reuses them.
# --without-fix leaves out server-reload-handshaker-factory.patch, to see the
# use-after-free it fixes. The other arguments go to reload-race (main.cc).
#
# Linux, with gcc or clang. Not run by test.sh: it builds abseil and libgrpc
# (about 20 minutes with 15 jobs). With the fix it prints "reload-race: OK";
# without, ASan stops it within seconds with a heap-use-after-free (or
# double-free) whose stacks run through add_handshakers.
set -euo pipefail

usage() { echo "usage: $0 DEPS_PREFIX WORKDIR [--without-fix] [reload-race args...]" >&2; exit 2; }
[[ $# -ge 2 ]] || usage
deps="$(cd "$1" && pwd)"
mkdir -p "$2"
work="$(cd "$2" && pwd)"
shift 2
fix=1
if [[ "${1:-}" == "--without-fix" ]]; then
    fix=0
    shift
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
recipe="${here}/.."
export PATH="${deps}/bin:${PATH}"
san="-fsanitize=address -fno-omit-frame-pointer -g1 -O1"

recipe_url() { sed -n 's/^  url: *//p' "$1/recipe.yaml" | head -1; }
recipe_sha() { sed -n 's/^  sha256: *"\{0,1\}\([0-9a-f]\{64\}\)"\{0,1\}/\1/p' "$1/recipe.yaml" | head -1; }

# fetch URL SHA256: download into WORKDIR once, check it, print its path.
fetch() {
    local f got
    f="${work}/$(basename "$1")"
    if [[ ! -f "${f}" ]]; then
        curl -fsSL --retry 3 -o "${f}.part" "$1"
        mv "${f}.part" "${f}"
    fi
    got="$(sha256sum "${f}" | awk '{ print $1 }')"
    [[ "${got}" == "$2" ]] || { echo "asan.sh: sha256 mismatch for ${f}: ${got}" >&2; exit 1; }
    echo "${f}"
}

# Abseil, from the abseil recipe's source (it has no patches).
absl="${work}/abseil"
if [[ ! -f "${absl}/lib/cmake/absl/abslConfig.cmake" ]]; then
    tgz="$(fetch "$(recipe_url "${recipe}/../abseil")" "$(recipe_sha "${recipe}/../abseil")")"
    rm -rf "${work}/src-abseil"
    mkdir -p "${work}/src-abseil"
    tar xzf "${tgz}" -C "${work}/src-abseil" --strip-components 1
    cmake -G Ninja -S "${work}/src-abseil" -B "${work}/build-abseil" \
        -DCMAKE_BUILD_TYPE=RelWithDebInfo \
        -DCMAKE_CXX_FLAGS="${san}" -DCMAKE_SHARED_LINKER_FLAGS=-fsanitize=address \
        -DBUILD_SHARED_LIBS=ON -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_CXX_STANDARD=17 \
        -DABSL_PROPAGATE_CXX_STD=ON -DABSL_BUILD_TESTING=OFF \
        -DCMAKE_INSTALL_PREFIX="${absl}" -DCMAKE_INSTALL_RPATH="${absl}/lib" \
        >"${work}/configure-abseil.log"
    cmake --build "${work}/build-abseil" >"${work}/build-abseil.log"
    cmake --install "${work}/build-abseil" >>"${work}/build-abseil.log"
    echo "asan.sh: abseil built"
fi

patches=()
while IFS= read -r p; do
    patches+=("${p}")
done < <(awk '/^patches:/ { p = 1; next } p && /^  - / { print $2; next } p { exit }' "${recipe}/recipe.yaml")
[[ ${#patches[@]} -gt 0 ]] || { echo "asan.sh: no patches in recipe.yaml" >&2; exit 1; }

if [[ ${fix} -eq 1 ]]; then tree=with-fix; else tree=without-fix; fi
src="${work}/src-grpc-${tree}"
build="${work}/build-grpc-${tree}"
if [[ ! -d "${src}" ]]; then
    tgz="$(fetch "$(recipe_url "${recipe}")" "$(recipe_sha "${recipe}")")"
    rm -rf "${src}.part"
    mkdir -p "${src}.part"
    tar xzf "${tgz}" -C "${src}.part" --strip-components 1
    for p in ${patches[@]+"${patches[@]}"}; do
        if [[ ${fix} -eq 0 && "${p}" == server-reload-handshaker-factory.patch ]]; then
            echo "asan.sh: leaving out ${p}"
            continue
        fi
        (cd "${src}.part" && patch -p1 -s < "${recipe}/${p}")
        echo "asan.sh: applied ${p}"
    done
    mv "${src}.part" "${src}"
fi

# build.sh moves protobuf's upb headers aside for the same reason: grpc builds
# its own upb, and protobuf's headers are another version.
upb_aside=""
restore_upb() {
    if [[ -n "${upb_aside}" ]]; then
        mv "${upb_aside}"/* "${deps}/include/"
        rmdir "${upb_aside}"
        upb_aside=""
    fi
}
trap restore_upb EXIT
if [[ -d "${deps}/include/upb" ]]; then
    upb_aside="$(mktemp -d)"
    mv "${deps}/include/upb" "${upb_aside}/"
    if [[ -d "${deps}/include/upb_generator" ]]; then
        mv "${deps}/include/upb_generator" "${upb_aside}/"
    fi
fi

cmake -G Ninja -S "${src}" -B "${build}" \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_C_FLAGS="${san}" -DCMAKE_CXX_FLAGS="${san} -std=c++17" \
    -DCMAKE_SHARED_LINKER_FLAGS=-fsanitize=address \
    -DBUILD_SHARED_LIBS=ON -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_CXX_STANDARD=17 \
    -DCMAKE_PREFIX_PATH="${absl};${deps}" \
    -DgRPC_BUILD_TESTS=OFF -DgRPC_DOWNLOAD_ARCHIVES=OFF -DgRPC_BUILD_CODEGEN=OFF \
    -DgRPC_BUILD_GRPC_CPP_PLUGIN=OFF -DgRPC_BUILD_GRPC_CSHARP_PLUGIN=OFF \
    -DgRPC_BUILD_GRPC_NODE_PLUGIN=OFF -DgRPC_BUILD_GRPC_OBJECTIVE_C_PLUGIN=OFF \
    -DgRPC_BUILD_GRPC_PHP_PLUGIN=OFF -DgRPC_BUILD_GRPC_PYTHON_PLUGIN=OFF \
    -DgRPC_BUILD_GRPC_RUBY_PLUGIN=OFF \
    -DgRPC_ABSL_PROVIDER=package -DgRPC_CARES_PROVIDER=package -DgRPC_PROTOBUF_PROVIDER=package \
    -DgRPC_RE2_PROVIDER=package -DgRPC_SSL_PROVIDER=package -DgRPC_ZLIB_PROVIDER=package \
    >"${work}/configure-grpc-${tree}.log"
cmake --build "${build}" --target grpc >"${work}/build-grpc-${tree}.log"
restore_upb
echo "asan.sh: libgrpc built (${tree})"

bin="${work}/reload-race-${tree}"
"${CXX:-c++}" ${san} -std=c++17 -I"${src}/include" -I"${deps}/include" "${here}/main.cc" \
    -o "${bin}" -L"${build}" -L"${absl}/lib" -L"${deps}/lib" -lgrpc -lgpr -lssl -lcrypto -pthread \
    -Wl,-rpath,"${build}" -Wl,-rpath,"${absl}/lib" -Wl,-rpath,"${deps}/lib"

# detect_odr_violation=0: libgrpc's shared upb libraries each carry upb's
# kWyhashSalt, which ASan reports at load, before main.
echo "asan.sh: running ${bin##*/} $*"
ASAN_OPTIONS="detect_leaks=0:detect_odr_violation=0:halt_on_error=1${ASAN_OPTIONS:+:${ASAN_OPTIONS}}" \
    "${bin}" "$@"
