#!/usr/bin/env bash
# recipes/twemoji-colr/build.sh — stage Mozilla's Twemoji colour emoji font.
#
# Nothing to compile. Upstream's release is one file, Twemoji.Mozilla.ttf;
# the source block of recipe.yaml (type prebuilt) names it and pins its
# sha256, and this script downloads it, checks it and installs it where
# fontconfig looks (share/fonts/truetype/twemoji). Reading url and sha256
# from recipe.yaml, as recipes/_common/whisper-cpp-model.sh does, keeps the
# pin in one place.
#
# The licence is upstream's LICENSE.md (Apache 2.0 for Mozilla's build,
# CC-BY 4.0 for Twitter's art), taken from the commit the v0.7.0 tag names
# and pinned by sha256 here, plus a NOTICE with the attribution CC-BY asks
# for.
#
# Deliberately does NOT source _common/env-${CVC_PLATFORM}.sh: the recipe is
# noarch, and the machine that builds it is whatever claimed the job (see
# recipes/ca-bundle/build.sh).
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"

# v0.7.0 is a lightweight tag on this commit.
UPSTREAM_COMMIT="c0460fdb2654dee584e75c4913bfa9fd2f873338"
LICENSE_URL="https://raw.githubusercontent.com/mozilla/twemoji-colr/${UPSTREAM_COMMIT}/LICENSE.md"
LICENSE_SHA256="64419edc28e9163204c3be73f835a8dfc34cd6c9b8f7d067bb685f119f839a99"

die() { echo "twemoji-colr: $*" >&2; exit 1; }

# One key of recipe.yaml's source block (two-space indent), quotes stripped.
source_field() {
    awk -v key="$1" '
        { sub(/\r$/, "") }
        /^source:/ { in_src = 1; next }
        /^[^ #]/ { in_src = 0 }
        in_src && $1 == key ":" { v = $2; gsub(/"/, "", v); print v; exit }
    ' "${RECIPE_DIR}/recipe.yaml"
}

# sha256 of a file, read on stdin so no host escapes the name in its output
# (GNU sha256sum prefixes a backslash when the name has one; see
# recipes/ca-bundle/build.sh).
sha256_of() {
    local h
    if command -v sha256sum >/dev/null 2>&1; then
        h="$(sha256sum < "$1" | awk '{print $1}')"
    elif command -v sha256 >/dev/null 2>&1; then
        h="$(sha256 -q < "$1")"
    elif command -v shasum >/dev/null 2>&1; then
        h="$(shasum -a 256 < "$1" | awk '{print $1}')"
    else
        h="$(openssl dgst -sha256 < "$1" | awk '{print $NF}')"
    fi
    echo "${h#\\}"
}

fetch_checked() {  # $1 = url, $2 = sha256, $3 = destination
    local actual
    echo "Downloading $1 ..." >&2
    curl -fsSL --retry 5 --retry-delay 3 -o "$3" "$1"
    actual="$(sha256_of "$3")"
    [ "${actual}" = "$2" ] || die "sha256 mismatch for $1: expected $2, got ${actual}"
}

FONT_URL="$(source_field url)"
FONT_SHA256="$(source_field sha256)"
[ -n "${FONT_URL}" ] && [ -n "${FONT_SHA256}" ] \
    || die "no source.url and source.sha256 in ${RECIPE_DIR}/recipe.yaml"

FONTDIR="${CVC_INSTALL_DIR}/share/fonts/truetype/twemoji"
DOCDIR="${CVC_INSTALL_DIR}/share/doc/twemoji-colr"
mkdir -p "${FONTDIR}" "${DOCDIR}"

fetch_checked "${FONT_URL}" "${FONT_SHA256}" "${FONTDIR}/Twemoji.Mozilla.ttf"
fetch_checked "${LICENSE_URL}" "${LICENSE_SHA256}" "${DOCDIR}/LICENSE.md"
chmod 0644 "${FONTDIR}/Twemoji.Mozilla.ttf" "${DOCDIR}/LICENSE.md"

# Quoted heredoc: nothing is expanded.
cat > "${DOCDIR}/NOTICE" << 'EOF'
Twemoji Mozilla 0.7.0 (Twemoji.Mozilla.ttf)
https://github.com/mozilla/twemoji-colr/releases/tag/v0.7.0

Twemoji graphics by Twitter, Inc. and other contributors
(https://github.com/twitter/twemoji), licensed under CC-BY 4.0:
https://creativecommons.org/licenses/by/4.0/

Built into a COLR/CPAL font by Mozilla; the build is Copyright 2016-2018
Mozilla Foundation, licensed under the Apache License 2.0:
http://www.apache.org/licenses/LICENSE-2.0

cvcpkg ships the release asset unchanged. LICENSE.md is upstream's licence
file from the same release.
EOF
chmod 0644 "${DOCDIR}/NOTICE"

echo "cvcpkg: installed Twemoji.Mozilla.ttf ${FONT_SHA256} -> ${FONTDIR}"
