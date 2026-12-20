#!/usr/bin/env bash
# recipes/ccache/build.sh — stage upstream's ccache release binary
# (linux, macos).
#
# ccache publishes signed release binaries on github.com/ccache/ccache. We
# download the one for the build host, verify its pinned sha256 and install it
# unchanged as bin/ccache, with the man page, upstream's license files and a
# pointer to the source. Nothing is compiled.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

VER="4.14.4"
BASE="https://github.com/ccache/ccache/releases/download/v${VER}"
# The source release: the license texts come from it (the binary archives
# carry LICENSE.md, which names GPL-3.0.txt and LGPL-3.0.txt; only some carry
# those files).
SRC_ASSET="ccache-${VER}.tar.gz"
SRC_SHA="8363eae5113ba3d11671fc71ef12f80bcd4c7fa68b5caf9a3ac184f8b9c03da1"

# Keep in step with recipe.yaml's source.artifacts and build.ps1.
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64|Linux-amd64)
        ASSET="ccache-${VER}-linux-x86_64-musl-static.tar.gz"
        SHA="0bc8e7d2f7f23a9c31d824955d51e6b61eb4ffbe32ae2615696769d87c3a07a2" ;;
    Linux-aarch64|Linux-arm64)
        ASSET="ccache-${VER}-linux-aarch64-musl-static.tar.gz"
        SHA="9d0232495e07dc10ba498b33a3650db339b8970ed022f254af6d8270250be490" ;;
    Darwin-x86_64|Darwin-arm64)
        # One universal binary for both architectures.
        ASSET="ccache-${VER}-darwin.tar.gz"
        SHA="de1429cbcd37d761c5b01153aa99f6f7df7b9a6796d0bd6661bea72782954c72" ;;
    *)
        echo "ccache: upstream publishes no binary for $(uname -s)-$(uname -m)" >&2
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
fetch "${BASE}/${SRC_ASSET}" "${CVC_BUILD_DIR}/${SRC_ASSET}" "${SRC_SHA}"
X="${CVC_BUILD_DIR}/extract"
S="${CVC_BUILD_DIR}/source"
rm -rf "${X}" "${S}"
mkdir -p "${X}" "${S}"
tar xzf "${CVC_BUILD_DIR}/${ASSET}" -C "${X}" --strip-components 1
tar xzf "${CVC_BUILD_DIR}/${SRC_ASSET}" -C "${S}" --strip-components 1 \
    "ccache-${VER}/GPL-3.0.txt" "ccache-${VER}/LGPL-3.0.txt"
for f in "${X}/ccache" "${X}/ccache.1" "${X}/LICENSE.md" "${S}/GPL-3.0.txt" "${S}/LGPL-3.0.txt"; do
    [ -f "${f}" ] || { echo "no $(basename "${f}") in the release archives" >&2; exit 1; }
done

BIN="${CVC_INSTALL_DIR}/bin"
MAN="${CVC_INSTALL_DIR}/share/man/man1"
LIC="${CVC_INSTALL_DIR}/share/licenses/ccache"
DOC="${CVC_INSTALL_DIR}/share/doc/ccache"
mkdir -p "${BIN}" "${MAN}" "${LIC}" "${DOC}"
cp "${X}/ccache" "${BIN}/ccache"
chmod 0755 "${BIN}/ccache"
cp "${X}/ccache.1" "${MAN}/ccache.1"
cp "${X}/LICENSE.md" "${S}/GPL-3.0.txt" "${S}/LGPL-3.0.txt" "${LIC}/"
cat > "${DOC}/SOURCE" <<EOF
ccache ${VER} is upstream's release binary from
${BASE}/${ASSET}
unchanged. It is licensed under the GNU General Public License, version 3 or
later; ../../licenses/ccache/ holds the license texts and LICENSE.md, which
lists the code it includes and their licenses.

Its source is the v${VER} tag of https://github.com/ccache/ccache:
  ${BASE}/${SRC_ASSET}
EOF

"${BIN}/ccache" --version | head -1
