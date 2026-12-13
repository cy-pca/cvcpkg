#!/usr/bin/env bash
# recipes/firefox-esr/build.sh — stage Mozilla's Firefox ESR release (linux, macos).
#
# Downloads the archive release.lock names for this host from
# archive.mozilla.org, checks its sha256 against the lock (whose values come
# from Mozilla's signed SHA256SUMS, see scripts/firefox_esr_lock.py) and lays
# Mozilla's tree out unchanged under libexec/firefox-esr:
#
#   linux  libexec/firefox-esr/         the tarball's firefox/ directory
#          bin/firefox                  -> ../libexec/firefox-esr/firefox
#   macos  libexec/firefox-esr/Firefox.app   the signed, notarised app, copied
#                                        whole with ditto and checked with
#                                        codesign before it is accepted
#          bin/firefox                  a launcher that execs the app's binary
#
# Not lib/: cvcpkg's relocation pass rewrites the install names of every
# lib/**/*.dylib on macOS and re-signs them ad hoc, which would break
# Mozilla's signature on the app.
#
# Linux only: distribution/policies.json turns off Firefox's built-in updater
# (the DisableAppUpdate enterprise policy), so the prefix keeps the release
# cvcpkg installed. On macOS the same file would have to go inside the sealed
# app, so it is not added there (see the recipe notes).
#
# This recipe is `redistributable: false`: it is built on the machine that
# installs it and never published (see docs/firefox.md).
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"
LOCK="${RECIPE_DIR}/release.lock"
RELEASE="$(awk '$1 == "release" { print $2 }' "${LOCK}")"
[ -n "${RELEASE}" ] || { echo "firefox-esr: release.lock has no release line" >&2; exit 1; }
VERSION="${RELEASE%esr}"
BASE="https://archive.mozilla.org/pub/firefox/releases/${RELEASE}"
DEST_REL="libexec/firefox-esr"
DEST="${CVC_INSTALL_DIR}/${DEST_REL}"
MOZILLA_TEAM_ID="43AQ936H96"   # Developer ID Application: Mozilla Corporation
MPL_URL="https://www.mozilla.org/media/MPL/2.0/index.txt"
MPL_SHA256="3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04"

case "$(uname -s)-$(uname -m)" in
    Linux-x86_64|Linux-amd64)   KEY="linux-x86_64" ;;
    Linux-aarch64|Linux-arm64)  KEY="linux-arm64" ;;
    Darwin-x86_64|Darwin-arm64) KEY="macos" ;;   # Mozilla's .dmg is universal
    *)
        echo "firefox-esr: Mozilla publishes no Firefox for $(uname -s)-$(uname -m)" >&2
        exit 1 ;;
esac

entry="$(grep "^${KEY} " "${LOCK}" || true)"
[ -n "${entry}" ] || { echo "firefox-esr: no ${KEY} entry in release.lock" >&2; exit 1; }
SHA="$(echo "${entry}" | awk '{ print $2 }')"
ARCHIVE="$(echo "${entry}" | cut -d' ' -f3-)"   # may contain spaces
URL="${BASE}/${ARCHIVE// /%20}"
OUT="${CVC_BUILD_DIR}/$(basename "${ARCHIVE}" | tr ' ' '-')"

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        echo "no sha256 tool found (tried sha256sum, shasum)" >&2
        return 1
    fi
}

echo "Downloading ${URL} ..."
curl -fSL --retry 3 -o "${OUT}" "${URL}"
got="$(sha256_of "${OUT}")"
if [ "${got}" != "${SHA}" ]; then
    echo "sha256 mismatch for ${ARCHIVE}: expected ${SHA}, got ${got}" >&2
    exit 1
fi
echo "sha256 OK (${got})"

rm -rf "${DEST}"
mkdir -p "$(dirname "${DEST}")" "${CVC_INSTALL_DIR}/bin"

if [ "${KEY}" = "macos" ]; then
    MNT="${CVC_BUILD_DIR}/dmg"
    mkdir -p "${MNT}"
    hdiutil attach -nobrowse -readonly -noautoopen -mountpoint "${MNT}" "${OUT}" >/dev/null
    detach() { hdiutil detach "${MNT}" -quiet 2>/dev/null || hdiutil detach "${MNT}" -force -quiet 2>/dev/null || true; }
    trap detach EXIT
    APP=""
    for a in "${MNT}"/*.app; do
        if [ -d "${a}" ]; then APP="${a}"; break; fi
    done
    [ -n "${APP}" ] || { echo "firefox-esr: no .app in ${ARCHIVE}" >&2; exit 1; }
    mkdir -p "${DEST}"
    ditto "${APP}" "${DEST}/Firefox.app"
    detach
    trap - EXIT

    codesign --verify --deep --strict "${DEST}/Firefox.app"
    team="$(codesign -dv "${DEST}/Firefox.app" 2>&1 | sed -n 's/^TeamIdentifier=//p')"
    if [ "${team}" != "${MOZILLA_TEAM_ID}" ]; then
        echo "firefox-esr: Firefox.app is signed by team '${team}', not Mozilla (${MOZILLA_TEAM_ID})" >&2
        exit 1
    fi
    echo "codesign OK (team ${team})"
    INI="${DEST}/Firefox.app/Contents/Resources/application.ini"

    # A launcher, not a symlink: the app finds its bundle from its own path.
    # That path must not hold a "..": started as bin/../libexec/..., Firefox
    # cannot find its bundle and stops with "Couldn't load XPCOM".
    cat > "${CVC_INSTALL_DIR}/bin/firefox" <<'EOF'
#!/bin/sh
# cvcpkg firefox-esr: run the Firefox ESR in this prefix.
prefix="$(cd "$(dirname "$0")/.." && pwd -P)"
exec "${prefix}/libexec/firefox-esr/Firefox.app/Contents/MacOS/firefox" "$@"
EOF
    chmod 0755 "${CVC_INSTALL_DIR}/bin/firefox"
else
    X="${CVC_BUILD_DIR}/extract"
    rm -rf "${X}"
    mkdir -p "${X}"
    tar -xJf "${OUT}" -C "${X}"
    [ -x "${X}/firefox/firefox" ] || { echo "firefox-esr: no firefox/firefox in ${ARCHIVE}" >&2; exit 1; }
    mv "${X}/firefox" "${DEST}"
    INI="${DEST}/application.ini"

    mkdir -p "${DEST}/distribution"
    cat > "${DEST}/distribution/policies.json" <<'EOF'
{
  "policies": {
    "DisableAppUpdate": true
  }
}
EOF
    # Mozilla's own install instructions link the launcher the same way; it
    # resolves its real directory through /proc/self/exe.
    ln -sfn "../${DEST_REL}/firefox" "${CVC_INSTALL_DIR}/bin/firefox"
fi
rm -f "${OUT}"

# Licence texts: Mozilla's archives carry none outside omni.ja (about:license).
LIC="${CVC_INSTALL_DIR}/share/licenses/firefox-esr"
mkdir -p "${LIC}"
echo "Downloading ${MPL_URL} ..."
curl -fSL --retry 3 -o "${LIC}/LICENSE" "${MPL_URL}"
got="$(sha256_of "${LIC}/LICENSE")"
[ "${got}" = "${MPL_SHA256}" ] || { echo "sha256 mismatch for ${MPL_URL}: got ${got}" >&2; exit 1; }
cat > "${LIC}/README" <<EOF
Firefox ${RELEASE} is Mozilla's release build, downloaded from
${BASE}/
Firefox's own code is under the Mozilla Public License 2.0 (LICENSE). The
third-party components it includes, and their licences, are listed in
about:license in the browser (packed in libexec/firefox-esr's omni.ja).
Source: ${BASE}/source/firefox-${RELEASE}.source.tar.xz
EOF

# Sanity check without starting Firefox (a Linux builder may lack its GTK 3
# libraries; test.sh launches it where it can).
ini_ver="$(sed -n 's/^Version=//p' "${INI}" | head -1 | tr -d '\r')"
if [ "${ini_ver}" != "${VERSION}" ]; then
    echo "firefox-esr: staged application.ini says Version=${ini_ver}, expected ${VERSION}" >&2
    exit 1
fi
echo "Firefox ${RELEASE} staged under ${DEST_REL}"
