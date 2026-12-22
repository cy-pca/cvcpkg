#!/usr/bin/env bash
# recipes/prometheus/test.sh — smoke test prometheus and promtool.
#
#  1. Both report the pinned version.
#  2. promtool: `check config` passes the shipped prometheus.yml; `check rules`
#     passes a good rule file and fails a broken one; `test rules` runs a unit
#     test of an alert.
#  3. prometheus: started on a free local port with a throwaway TSDB, it
#     answers /-/ready and scrapes itself (`up` is 1 through the query API).
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="3.17.0"

echo "-- prometheus smoke test (${CVC_PLATFORM:-native}) --"

PROM="${CVC_INSTALL_DIR}/bin/prometheus"
PT="${CVC_INSTALL_DIR}/bin/promtool"
for b in "${PROM}" "${PT}"; do
    [ -x "${b}" ] || { echo "FAIL: ${b} missing or not executable"; exit 1; }
    v="$("${b}" --version 2>&1)"
    v="${v%%$'\n'*}"   # first line; no `| head -1` under pipefail (SIGPIPE)
    echo "  ${v}"
    case "${v}" in
        *" version ${EXPECT_VER} "*) ;;
        *) echo "FAIL: expected version ${EXPECT_VER}"; exit 1 ;;
    esac
done

T="$(mktemp -d)"
PROM_PID=""
cleanup() {
    if [ -n "${PROM_PID}" ]; then kill "${PROM_PID}" 2>/dev/null || true; wait "${PROM_PID}" 2>/dev/null || true; fi
    rm -rf "${T}"
}
trap cleanup EXIT

"${PT}" check config "${CVC_INSTALL_DIR}/share/prometheus/prometheus.yml" >/dev/null
echo "  OK: promtool check config (shipped prometheus.yml)"

cat > "${T}/rules.yml" <<'EOF'
groups:
  - name: node
    rules:
      - alert: InstanceDown
        expr: up == 0
        for: 5m
        labels:
          severity: page
        annotations:
          summary: "{{ $labels.instance }} is down"
EOF
"${PT}" check rules "${T}/rules.yml" >/dev/null
echo "  OK: promtool check rules (good file)"
sed 's/up == 0/up === 0/' "${T}/rules.yml" > "${T}/bad.yml"
if "${PT}" check rules "${T}/bad.yml" >/dev/null 2>&1; then
    echo "FAIL: promtool accepted a broken expression"; exit 1
fi
echo "  OK: promtool check rules rejects a broken expression"

cat > "${T}/rules_test.yml" <<'EOF'
rule_files:
  - rules.yml
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'up{job="node", instance="sw1:9100"}'
        values: '1 1 0 0 0 0 0 0 0'
    alert_rule_test:
      - eval_time: 3m
        alertname: InstanceDown
        exp_alerts: []
      - eval_time: 8m
        alertname: InstanceDown
        exp_alerts:
          - exp_labels:
              severity: page
              job: node
              instance: sw1:9100
            exp_annotations:
              summary: "sw1:9100 is down"
EOF
(cd "${T}" && "${PT}" test rules rules_test.yml >/dev/null)
echo "  OK: promtool test rules (InstanceDown fires after 5m)"

ready=""
for _ in 1 2 3 4 5; do
    PORT=$((20000 + RANDOM % 20000))
    cat > "${T}/prom.yml" <<EOF
global:
  scrape_interval: 1s
scrape_configs:
  - job_name: self
    static_configs:
      - targets: ["127.0.0.1:${PORT}"]
EOF
    "${PROM}" --config.file="${T}/prom.yml" --storage.tsdb.path="${T}/tsdb" \
        --web.listen-address="127.0.0.1:${PORT}" >"${T}/prom.log" 2>&1 &
    PROM_PID=$!
    for _ in $(seq 1 100); do
        ready="$(curl -fsS "http://127.0.0.1:${PORT}/-/ready" 2>/dev/null || true)"
        [ -n "${ready}" ] && break
        kill -0 "${PROM_PID}" 2>/dev/null || break
        sleep 0.2
    done
    [ -n "${ready}" ] && break
    kill "${PROM_PID}" 2>/dev/null || true
    wait "${PROM_PID}" 2>/dev/null || true
    PROM_PID=""
done
[ -n "${ready}" ] || { tail -20 "${T}/prom.log"; echo "FAIL: prometheus never became ready"; exit 1; }
echo "  /-/ready: ${ready}"

up=""
for _ in $(seq 1 30); do
    up="$(curl -fsS "http://127.0.0.1:${PORT}/api/v1/query?query=up" 2>/dev/null || true)"
    case "${up}" in *'"value":['*',"1"]'*) break ;; esac
    sleep 0.5
done
case "${up}" in
    *'"value":['*',"1"]'*) echo "  OK: prometheus scraped itself (up == 1)" ;;
    *) echo "  query: ${up}"; echo "FAIL: up is not 1"; exit 1 ;;
esac

echo "-- prometheus smoke test passed --"
