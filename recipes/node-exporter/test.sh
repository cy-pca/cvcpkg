#!/usr/bin/env bash
# recipes/node-exporter/test.sh — smoke test the staged node_exporter.
#
#  1. `node_exporter --version` reports the pinned release.
#  2. Started on a free local port, it serves /metrics with its build_info
#     (version 1.13.1) and host metrics from /proc (node_cpu_seconds_total,
#     node_memory_MemTotal_bytes).
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="1.13.1"

echo "-- node-exporter smoke test (${CVC_PLATFORM:-native}) --"

NE="${CVC_INSTALL_DIR}/bin/node_exporter"
[ -x "${NE}" ] || { echo "FAIL: ${NE} missing or not executable"; exit 1; }
v="$("${NE}" --version 2>&1)"
v="${v%%$'\n'*}"   # first line; no `| head -1` under pipefail (SIGPIPE)
echo "  ${v}"
case "${v}" in
    "node_exporter, version ${EXPECT_VER} "*) ;;
    *) echo "FAIL: expected node_exporter ${EXPECT_VER}"; exit 1 ;;
esac

T="$(mktemp -d)"
NE_PID=""
cleanup() {
    if [ -n "${NE_PID}" ]; then kill "${NE_PID}" 2>/dev/null || true; wait "${NE_PID}" 2>/dev/null || true; fi
    rm -rf "${T}"
}
trap cleanup EXIT

metrics=""
for _ in 1 2 3 4 5; do
    PORT=$((20000 + RANDOM % 20000))
    "${NE}" --web.listen-address="127.0.0.1:${PORT}" >"${T}/ne.log" 2>&1 &
    NE_PID=$!
    for _ in $(seq 1 50); do
        metrics="$(curl -fsS "http://127.0.0.1:${PORT}/metrics" 2>/dev/null || true)"
        [ -n "${metrics}" ] && break
        kill -0 "${NE_PID}" 2>/dev/null || break
        sleep 0.2
    done
    [ -n "${metrics}" ] && break
    kill "${NE_PID}" 2>/dev/null || true
    wait "${NE_PID}" 2>/dev/null || true
    NE_PID=""
done
[ -n "${metrics}" ] || { tail -20 "${T}/ne.log"; echo "FAIL: node_exporter never served /metrics"; exit 1; }

# Here-strings, not `echo | grep -q`: grep -q exits at the first match and
# pipefail would report the writer's SIGPIPE.
grep -q "^node_exporter_build_info{.*version=\"${EXPECT_VER}\"" <<<"${metrics}" \
    || { echo "FAIL: no node_exporter_build_info for ${EXPECT_VER}"; exit 1; }
for m in node_cpu_seconds_total node_memory_MemTotal_bytes; do
    grep -q "^${m}" <<<"${metrics}" || { echo "FAIL: no ${m} in /metrics"; exit 1; }
done
echo "  OK: /metrics on 127.0.0.1:${PORT} ($(grep -vc '^#' <<<"${metrics}") samples)"

echo "-- node-exporter smoke test passed --"
