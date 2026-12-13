#!/usr/bin/env bash
# recipes/geckodriver/test.sh — smoke test the staged geckodriver.
#
#  1. `geckodriver --version` reports the pinned release.
#  2. It serves WebDriver: started on a free local port with no browser, its
#     /status endpoint answers {"ready": true}. (firefox-esr's test.sh runs a
#     whole headless session through it.)
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="0.37.1"

echo "-- geckodriver smoke test (${CVC_PLATFORM:-native}) --"

GD="${CVC_INSTALL_DIR}/bin/geckodriver"
[ -f "${GD}.exe" ] && GD="${GD}.exe"
[ -x "${GD}" ] || { echo "FAIL: ${GD} missing or not executable"; exit 1; }

out="$("${GD}" --version 2>&1 | tr -d '\r')"
echo "${out}" | head -1 | sed 's/^/  /'
case "$(echo "${out}" | head -1)" in
    "geckodriver ${EXPECT_VER} "*|"geckodriver ${EXPECT_VER}") echo "  OK: geckodriver ${EXPECT_VER}" ;;
    *) echo "FAIL: expected geckodriver ${EXPECT_VER}"; exit 1 ;;
esac

T="$(mktemp -d)"
GD_PID=""
cleanup() {
    if [ -n "${GD_PID}" ]; then kill "${GD_PID}" 2>/dev/null || true; wait "${GD_PID}" 2>/dev/null || true; fi
    rm -rf "${T}"
}
trap cleanup EXIT

# A port in 20000-39999; try a few in case one is taken.
status=""
for attempt in 1 2 3 4 5; do
    PORT=$((20000 + RANDOM % 20000))
    "${GD}" --host 127.0.0.1 --port "${PORT}" >"${T}/gd.log" 2>&1 &
    GD_PID=$!
    for _ in $(seq 1 50); do
        status="$(curl -fsS "http://127.0.0.1:${PORT}/status" 2>/dev/null || true)"
        [ -n "${status}" ] && break
        kill -0 "${GD_PID}" 2>/dev/null || break
        sleep 0.2
    done
    [ -n "${status}" ] && break
    kill "${GD_PID}" 2>/dev/null || true
    wait "${GD_PID}" 2>/dev/null || true
    GD_PID=""
done
[ -n "${status}" ] || { cat "${T}/gd.log"; echo "FAIL: geckodriver never answered /status"; exit 1; }
echo "  /status: ${status}"
echo "${status}" | grep -q '"ready": *true' || { echo "FAIL: geckodriver is not ready"; exit 1; }
echo "  OK: geckodriver serves WebDriver on 127.0.0.1:${PORT}"

echo "-- geckodriver smoke test passed --"
