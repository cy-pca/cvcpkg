#!/usr/bin/env bash
# recipes/geckodriver/build.sh — stage Mozilla's geckodriver release binary
# (linux, macos).
#
# Mozilla publishes geckodriver only as release binaries on the release page
# of github.com/mozilla/geckodriver. We download the one for the build host,
# verify its pinned sha256 and install it unchanged as bin/geckodriver, with
# the MPL-2.0 text and a pointer to the source. Nothing is compiled.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="0.37.1"
SRC_REV="300705c65d1b"   # mozilla-central changeset in the 0.37.1 release notes
BASE="https://github.com/mozilla/geckodriver/releases/download/v${VER}"
MPL_URL="https://www.mozilla.org/media/MPL/2.0/index.txt"
MPL_SHA256="3f3d9e0024b1921b067d6f7f88deb4a60cbe7a78e76c64e3f1d7fc3b779b9d04"

# Keep in step with recipe.yaml's source.artifacts and build.ps1.
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64|Linux-amd64)
        ASSET="geckodriver-v${VER}-linux64.tar.gz"
        SHA="e815130ea95983e162ae91843b48d3a3ce991735635fce83a647afde21e09f7e" ;;
    Linux-aarch64|Linux-arm64)
        ASSET="geckodriver-v${VER}-linux-aarch64.tar.gz"
        SHA="8fd90b951422fbad5b56539fb344dff66eb3f986d615d8d6fde9f1f62dad610c" ;;
    Darwin-x86_64|Darwin-arm64)
        # One universal binary for both architectures.
        ASSET="geckodriver-v${VER}-macos.tar.gz"
        SHA="d02b3f7003f999caf90974a2ef5da0286c05d01cee19112c86846d759fdba4f5" ;;
    *)
        echo "geckodriver: Mozilla publishes no binary for $(uname -s)-$(uname -m)" >&2
        exit 1 ;;
esac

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

fetch() {  # $1 = url, $2 = output file, $3 = expected sha256
    echo "Downloading $1 ..."
    curl -fSL --retry 3 -o "$2" "$1"
    local got
    got="$(sha256_of "$2")"
    if [ "${got}" != "$3" ]; then
        echo "sha256 mismatch for $1: expected $3, got ${got}" >&2
        exit 1
    fi
    echo "sha256 OK (${got})"
}

fetch "${BASE}/${ASSET}" "${CVC_BUILD_DIR}/${ASSET}" "${SHA}"
X="${CVC_BUILD_DIR}/extract"
rm -rf "${X}"
mkdir -p "${X}" "${CVC_INSTALL_DIR}/bin"
tar xzf "${CVC_BUILD_DIR}/${ASSET}" -C "${X}"
[ -f "${X}/geckodriver" ] || { echo "no geckodriver in ${ASSET}" >&2; exit 1; }
cp "${X}/geckodriver" "${CVC_INSTALL_DIR}/bin/geckodriver"
chmod 0755 "${CVC_INSTALL_DIR}/bin/geckodriver"

LIC="${CVC_INSTALL_DIR}/share/licenses/geckodriver"
DOC="${CVC_INSTALL_DIR}/share/doc/geckodriver"
mkdir -p "${LIC}" "${DOC}"
fetch "${MPL_URL}" "${LIC}/LICENSE" "${MPL_SHA256}"
cat > "${DOC}/SOURCE" <<EOF
geckodriver ${VER} is Mozilla's release binary from
${BASE}/${ASSET}
unchanged. It is licensed under the Mozilla Public License 2.0 (../../licenses/geckodriver/LICENSE).

Its source is testing/geckodriver in mozilla-central, changeset ${SRC_REV}:
  https://hg.mozilla.org/mozilla-central/file/${SRC_REV}/testing/geckodriver
  https://hg.mozilla.org/mozilla-central/archive/${SRC_REV}.tar.gz/testing/geckodriver/
EOF

"${CVC_INSTALL_DIR}/bin/geckodriver" --version | head -1
