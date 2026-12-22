#!/usr/bin/env bash
# Spike record (docs/spikes/2026-12-infrastructure.md), not a supported tool.
# Run with no network: unshare -rn bash offline-lockfile-signature-tests.sh <scratch-dir>, where <scratch-dir>
# holds mirror/ (archives + catalog-file.json from make_catalog.py) and, for
# the signature cases, xdg/cvcpkg/keys (cvcpkg key generate) and a
# mirror/catalog-file-badsig.json with one signature character changed.
set -u
SP="$1"; CAT="$SP/mirror/catalog-file.json"
export CVCPKG_CACHE="$SP/cache-offline" CVCPKG_TELEMETRY=0
rm -rf "$SP/sig-"* "$SP/sync-"*
echo "== 5a. --require-signatures, signed opentofu, key in keyring"
XDG_CONFIG_HOME="$SP/xdg" cvcpkg install opentofu --require-signatures --catalog "$CAT" --prefix "$SP/sig-a" 2>&1 | grep -E 'signature|done|rror' | head -3
echo "== 5b. --require-signatures, unsigned prometheus"
XDG_CONFIG_HOME="$SP/xdg" cvcpkg install prometheus --require-signatures --catalog "$CAT" --prefix "$SP/sig-b" 2>&1 | grep -E 'signature|done|rror' | head -3
echo "== 5c. --require-signatures, tampered signature"
XDG_CONFIG_HOME="$SP/xdg" cvcpkg install opentofu --require-signatures --catalog "$SP/mirror/catalog-file-badsig.json" --prefix "$SP/sig-c" 2>&1 | grep -E 'signature|done|rror' | head -3
echo "== 5d. --require-signatures, signed, but key NOT in keyring"
XDG_CONFIG_HOME="$SP/xdg-empty" cvcpkg install opentofu --require-signatures --catalog "$CAT" --prefix "$SP/sig-d" 2>&1 | grep -E 'signature|done|rror|key' | head -3
echo "== 5e. default install (no flag), tampered signature"
XDG_CONFIG_HOME="$SP/xdg" cvcpkg install opentofu --catalog "$SP/mirror/catalog-file-badsig.json" --prefix "$SP/sig-e" 2>&1 | grep -E 'signature|done|rror' | head -3
echo "== 6. unpinned install into a prefix whose lockfile has 1.13.11"
cvcpkg install opentofu --catalog "$CAT" --prefix "$SP/off-b" 2>&1 | grep -E 'done|keep|already|opentofu' | head -3; "$SP/off-b/bin/tofu" version | head -1
echo "== 7. replay a copied lockfile into an empty prefix with sync"
mkdir -p "$SP/sync-a/share/libcvc-deps"; cp "$SP/off-a/share/libcvc-deps/lockfile.yaml" "$SP/sync-a/share/libcvc-deps/"
cvcpkg sync --help 2>&1 | sed -n 1,6p
cvcpkg sync --prefix "$SP/sync-a" 2>&1 | tail -4
ls "$SP/sync-a/bin" 2>/dev/null | tr '\n' ' '; echo
SP="$1"
export CVCPKG_TELEMETRY=0
echo "== 5c. tampered signature, full output"
rm -rf "$SP/sig-c"; XDG_CONFIG_HOME="$SP/xdg" CVCPKG_CACHE="$SP/cache-offline" cvcpkg install opentofu --require-signatures --catalog "$SP/mirror/catalog-file-badsig.json" --prefix "$SP/sig-c" 2>&1 | tail -4; echo "rc=${PIPESTATUS[0]}"
echo "== 8. sync from a lockfile whose URLs point at cvcpkg.org (unreachable here)"
for c in warm empty; do
  rm -rf "$SP/sync-$c"; mkdir -p "$SP/sync-$c/share/libcvc-deps"
  sed "s#file://$SP/mirror/archives#https://cvcpkg.org/v1/download#" "$SP/off-a/share/libcvc-deps/lockfile.yaml" > "$SP/sync-$c/share/libcvc-deps/lockfile.yaml"
  if [ $c = warm ]; then cache="$SP/cache-offline"; else cache="$SP/cache-none"; rm -rf "$cache"; fi
  echo "-- cache $c"; CVCPKG_CACHE="$cache" cvcpkg sync --prefix "$SP/sync-$c" 2>&1 | tail -2; ls "$SP/sync-$c/bin" 2>/dev/null | grep -c . 
done
