#!/usr/bin/env bash
# recipes/curl/test.sh — smoke test for the curl install tree.
#
# Runs the built curl and prints its version and features (curl_version_info's,
# which libcurl reports), so the build log shows what the bundle can do. On
# Windows it fails unless libz is among them: that build links cvcpkg's zlib
# (build.ps1), and a libcurl without it decodes no gzip or deflate body.
#
# A host-delegated Windows cross build (CVC_WINHOST=1: a WSL builder whose host
# ran build.ps1, docs/cvcpkg-builder-wsl-windows-cross.md) brings back Windows
# binaries this side cannot run. There the check reads what libcurl was built
# with instead: curl's CMake writes its features to libcurl.pc's
# supported_features, and libcurl's DLL names zlib's DLL among its imports.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

echo "-- curl smoke test (${CVC_PLATFORM:-native}) --"

if [[ "${CVC_WINHOST:-}" == "1" ]]; then
    pc="${CVC_INSTALL_DIR}/lib/pkgconfig/libcurl.pc"
    [[ -f "${pc}" ]] || { echo "FAIL: lib/pkgconfig/libcurl.pc not found"; exit 1; }
    features="$(sed -n 's/^supported_features="\(.*\)"$/\1/p' "${pc}")"
    echo "libcurl.pc supported_features: ${features}"
    case " ${features} " in
        *" libz "*) echo "OK: libz is among libcurl's features (libcurl.pc)" ;;
        *) echo "FAIL: libcurl was built without libz (features: ${features})"; exit 1 ;;
    esac
    dll="$(compgen -G "${CVC_INSTALL_DIR}/bin/libcurl*.dll" | head -n 1 || true)"
    [[ -n "${dll}" ]] || { echo "FAIL: bin/libcurl*.dll not found"; exit 1; }
    grep -aqiE 'zlib[0-9d]*\.dll' "${dll}" \
        || { echo "FAIL: ${dll##*/} imports no zlib DLL"; exit 1; }
    echo "OK: ${dll##*/} imports zlib's DLL"
    echo "-- curl smoke test passed (delegated Windows build, not run) --"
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
