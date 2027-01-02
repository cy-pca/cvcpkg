#!/usr/bin/env bash
# recipes/zig/build.sh — download and stage the official Zig release.
#
# ziglang.org publishes one archive per OS/arch: a directory holding the zig
# executable, lib/ (standard library, compiler-rt, libc and libc++ sources),
# doc/langref.html, LICENSE and README.md. We download the one matching the
# build host, verify its pinned sha256, and stage it as bin/zig + lib/zig/ +
# share/doc/zig/. Nothing is compiled. Windows uses build.ps1.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

ZIG_VER="0.17.1"
BASE="https://ziglang.org/download/${ZIG_VER}"

case "$(uname -m)" in
    x86_64|amd64)  ARCH="x86_64" ;;
    aarch64|arm64) ARCH="aarch64" ;;
    *) echo "Unsupported host arch: $(uname -m)" >&2; exit 1 ;;
esac
case "$(uname -s)" in
    Linux)   OS="linux" ;;
    Darwin)  OS="macos" ;;
    FreeBSD) OS="freebsd" ;;
    *) echo "Unsupported host OS: $(uname -s)" >&2; exit 1 ;;
esac

# From https://ziglang.org/download/index.json for 0.17.1 (each file's minisign
# signature checked, see recipe.yaml). Keep in step with recipe.yaml's
# source.artifacts and build.ps1's $expected.
sha_for() {
    case "$1" in
        x86_64-linux)   echo "3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a" ;;
        aarch64-linux)  echo "a1546d5646eb184437918d6635ca6b762a0e889eac09cef720ee7a1ed3fe7795" ;;
        x86_64-macos)   echo "9af07b20319fbd0c92ee46ad23e81d6a782b1aaea2cfb8dcbff35f1d2c7ddbb7" ;;
        aarch64-macos)  echo "75f1bc7a1e9852f17ec9a0c1895f767c4ec56d46bc8a834920eece1d0359dd8d" ;;
        x86_64-freebsd) echo "fd8b9728f05db2a9942fc1f18087c0e0d6dfccb7a51557b06cf026d3e4c78542" ;;
        *) echo "" ;;
    esac
}

# Hash from stdin: with a FILE operand that contains a backslash (a native
# Windows path) coreutils escapes the output line with a leading '\'.
sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum < "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 < "$1" | awk '{print $1}'
    elif command -v sha256 >/dev/null 2>&1; then
        sha256 -q < "$1"
    else
        echo "no sha256 tool found (tried sha256sum, shasum, sha256)" >&2
        return 1
    fi
}

DIST="zig-${ARCH}-${OS}-${ZIG_VER}"
TARBALL="${DIST}.tar.xz"
ARCHIVE="${CVC_BUILD_DIR}/${TARBALL}"
EXPECTED="$(sha_for "${ARCH}-${OS}")"
[ -n "${EXPECTED}" ] || { echo "No pinned sha256 for ${ARCH}-${OS}" >&2; exit 1; }

echo "Downloading ${BASE}/${TARBALL}..."
curl -fSL --retry 3 -o "${ARCHIVE}" "${BASE}/${TARBALL}"

ACTUAL="$(sha256_of "${ARCHIVE}")"
if [ "${ACTUAL}" != "${EXPECTED}" ]; then
    echo "sha256 mismatch for ${TARBALL}: expected ${EXPECTED}, got ${ACTUAL}" >&2
    exit 1
fi
echo "sha256 OK (${ACTUAL})"

tar xJf "${ARCHIVE}" -C "${CVC_BUILD_DIR}"
rm -f "${ARCHIVE}"
SRC="${CVC_BUILD_DIR}/${DIST}"
[ -x "${SRC}/zig" ] && [ -f "${SRC}/lib/std/std.zig" ] \
    || { echo "unexpected archive layout (no zig + lib/std/std.zig in ${DIST}/)" >&2; exit 1; }

# zig finds its lib directory by searching each parent of its own resolved
# path for lib/zig/std/std.zig, so bin/zig + lib/zig/ is a layout it knows.
mkdir -p "${CVC_INSTALL_DIR}/bin" "${CVC_INSTALL_DIR}/lib" "${CVC_INSTALL_DIR}/share/doc/zig"
rm -rf "${CVC_INSTALL_DIR}/lib/zig"
mv "${SRC}/lib" "${CVC_INSTALL_DIR}/lib/zig"
cp -p "${SRC}/zig" "${CVC_INSTALL_DIR}/bin/zig"
cp -p "${SRC}/LICENSE" "${SRC}/README.md" "${SRC}/doc/langref.html" "${CVC_INSTALL_DIR}/share/doc/zig/"
rm -rf "${SRC}"

# Prove the staged toolchain runs on this host and found its own lib/zig.
"${CVC_INSTALL_DIR}/bin/zig" version
env -u ZIG_LIB_DIR "${CVC_INSTALL_DIR}/bin/zig" env
