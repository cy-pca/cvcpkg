#!/usr/bin/env bash
# recipes/grpc/test.sh — smoke test for gRPC install.
#
# Every platform checks that credentials.h has the marker
# server-reload-handshaker-factory.patch adds. On Linux it also builds
# reload-race/ against the installed package and runs it for 10 s: a server
# whose certificate config fetcher reloads on every handshake, on a port with a
# socket per local address, with every CPU kept busy. Without the patch it
# crashed in 1-6 s on two sockets (12 of 12 runs on a 32-thread workstation):
# a use-after-free of the old handshaker factory. A host with one address can't
# give the port two sockets, and the run is skipped.
set -euo pipefail
: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

echo "-- gRPC smoke test --"

test -f "${CVC_INSTALL_DIR}/include/grpcpp/grpcpp.h" \
    || { echo "FAIL: grpcpp headers not found"; exit 1; }
grep -q '^#define CVCPKG_GRPC_SSL_SERVER_FETCHER_RELOAD_SAFE 1' "${CVC_INSTALL_DIR}/include/grpc/credentials.h" \
    || { echo "FAIL: include/grpc/credentials.h has no CVCPKG_GRPC_SSL_SERVER_FETCHER_RELOAD_SAFE"; exit 1; }
echo "  OK: server-reload-handshaker-factory.patch is in (credentials.h)"

for tool in grpc_cpp_plugin grpc_python_plugin; do
    if [[ -x "${CVC_INSTALL_DIR}/bin/${tool}" ]]; then
        echo "  OK: ${tool} found"
    else
        echo "  WARN: ${tool} not found (may be OK on some platforms)"
    fi
done

if [[ "${CVC_PLATFORM:-}" == "linux" ]]; then
    P="${CVC_INSTALL_DIR}"
    D="${CVC_DEPS_PREFIX:-}"
    B="${CVC_BUILD_PREFIX:-}"
    PATH="${B:+${B}/bin:}${D:+${D}/bin:}${PATH}"
    if ! command -v cmake >/dev/null 2>&1 || ! command -v c++ >/dev/null 2>&1; then
        echo "  WARN: no cmake or c++ in the test shell; reload-race skipped"
    else
        TMPDIR_T=$(mktemp -d)
        trap 'rm -rf "${TMPDIR_T}"' EXIT
        _gen=()
        command -v ninja >/dev/null 2>&1 && _gen=(-G Ninja)
        cmake ${_gen[@]+"${_gen[@]}"} -S "$(dirname "${BASH_SOURCE[0]}")/reload-race" -B "${TMPDIR_T}/b" \
            -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_PREFIX_PATH="${P}${D:+;${D}}" >"${TMPDIR_T}/configure.log" \
            || { cat "${TMPDIR_T}/configure.log"; echo "FAIL: reload-race does not configure"; exit 1; }
        cmake --build "${TMPDIR_T}/b" \
            || { echo "FAIL: reload-race does not build"; exit 1; }
        rc=0
        LD_LIBRARY_PATH="${P}/lib${D:+:${D}/lib}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}" \
            timeout 120 "${TMPDIR_T}/b/reload-race" --seconds 10 || rc=$?
        case "${rc}" in
        0) echo "  OK: reload-race (certificate reloads on a port with several sockets)" ;;
        77) echo "  WARN: reload-race skipped (see its SKIP line)" ;;
        *) echo "FAIL: reload-race exited ${rc}"; exit 1 ;;
        esac
    fi
fi

echo "-- gRPC smoke test passed --"
