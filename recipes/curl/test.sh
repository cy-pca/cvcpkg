#!/usr/bin/env bash
# recipes/curl/test.sh — smoke test for the curl install tree.
#
# Runs the built curl and prints its version and features (curl_version_info's,
# which libcurl reports), so the build log shows what the bundle can do. On
# Windows it fails unless libz is among them: that build links cvcpkg's zlib
# (build.ps1), and a libcurl without it decodes no gzip or deflate body.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

echo "-- curl smoke test (${CVC_PLATFORM:-native}) --"

if [[ "${CVC_WINHOST:-}" == "1" ]]; then
    # A host-delegated Windows cross build: the install tree holds Windows
    # binaries this side cannot run.
    echo "SKIP: Windows binaries built on a delegated host"
    exit 0
fi

curl_bin="${CVC_INSTALL_DIR}/bin/curl"
[[ -x "${curl_bin}" || -x "${curl_bin}.exe" ]] \
    || { echo "FAIL: bin/curl not found"; exit 1; }
[[ -x "${curl_bin}.exe" ]] && curl_bin="${curl_bin}.exe"

version="$("${curl_bin}" -V)"
echo "${version}"

features="$(printf '%s\n' "${version}" | sed -n 's/^Features: //p')"
[[ -n "${features}" ]] || { echo "FAIL: curl -V printed no Features line"; exit 1; }

if [[ "${CVC_PLATFORM:-}" == "windows" ]]; then
    case " ${features} " in
        *" libz "*) echo "OK: libz is among libcurl's features" ;;
        *) echo "FAIL: libcurl has no libz on Windows (features: ${features})"; exit 1 ;;
    esac
fi

echo "-- curl smoke test passed --"
