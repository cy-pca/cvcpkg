#!/usr/bin/env bash
# Spike record (docs/spikes/2026-12-infrastructure.md), not a supported tool.
# Run with no network: unshare -rn bash offline-install-tests.sh <scratch-dir>, where <scratch-dir>
# holds mirror/ (archives + catalog-file.json from make_catalog.py) and, for
# the signature cases, xdg/cvcpkg/keys (cvcpkg key generate) and a
# mirror/catalog-file-badsig.json with one signature character changed.
set -u
SP="$1"; CAT="$SP/mirror/catalog-file.json"
export CVCPKG_CACHE="$SP/cache-offline" XDG_CONFIG_HOME="$SP/xdg" CVCPKG_TELEMETRY=0
rm -rf "$CVCPKG_CACHE" "$SP/off-a" "$SP/off-b"
echo "== network check"; curl -sS -m 5 -o /dev/null https://cvcpkg.org/healthz; echo "curl rc=$?"
echo "== 1. install 6 tools + python312 from the file catalog"
cvcpkg install opentofu terraform-provider-incus prometheus node-exporter gnmic python312 --catalog "$CAT" --prefix "$SP/off-a" 2>&1 | tail -4
"$SP/off-a/bin/tofu" version | head -1; "$SP/off-a/bin/python3.12" -c 'import ssl, sqlite3; print("python", ssl.OPENSSL_VERSION)'
echo "== 2. pin opentofu==1.13.11 in a second prefix (side by side)"
cvcpkg install opentofu==1.13.11+cvc.1 --catalog "$CAT" --prefix "$SP/off-b" 2>&1 | tail -1
"$SP/off-b/bin/tofu" version | head -1; "$SP/off-a/bin/tofu" version | head -1
echo "== 3. upgrade off-b"
cvcpkg upgrade --help >/dev/null 2>&1; cvcpkg upgrade opentofu --catalog "$CAT" --prefix "$SP/off-b" 2>&1 | tail -3
"$SP/off-b/bin/tofu" version | head -1
echo "== 4. roll back off-b by pinning the old version"
cvcpkg install opentofu==1.13.11+cvc.1 --catalog "$CAT" --prefix "$SP/off-b" 2>&1 | tail -3
"$SP/off-b/bin/tofu" version | head -1; grep -A2 'name: opentofu' "$SP/off-b/share/libcvc-deps/lockfile.yaml"
