#!/usr/bin/env bash
# recipes/zig015/build.sh — download and stage the official Zig 0.15.2 release.
#
# The `zig` recipe's build.sh at 0.15.2, for Linux only: ziglang.org's archive
# holds the zig executable, lib/ (standard library, compiler-rt, libc and
# libc++ sources), doc/langref.html, LICENSE and README.md. We download the
# one matching the build host, verify its pinned sha256, and stage it as
# bin/zig + lib/zig/ + share/doc/zig/. Nothing is compiled.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"

ZIG_VER="0.15.2"
BASE="https://ziglang.org/download/${ZIG_VER}"

case "$(uname -m)" in
    x86_64|amd64)  ARCH="x86_64" ;;
    aarch64|arm64) ARCH="aarch64" ;;
    *) echo "Unsupported host arch: $(uname -m)" >&2; exit 1 ;;
esac
[ "$(uname -s)" = Linux ] || { echo "zig015 builds on Linux only, not $(uname -s)" >&2; exit 1; }

# From https://ziglang.org/download/index.json for 0.15.2 (each file's minisign
# signature checked, see recipe.yaml). Keep in step with recipe.yaml's
# source.artifacts.
sha_for() {
    case "$1" in
        x86_64)  echo "02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239" ;;
        aarch64) echo "958ed7d1e00d0ea76590d27666efbf7a932281b3d7ba0c6b01b0ff26498f667f" ;;
        *) echo "" ;;
    esac
}

DIST="zig-${ARCH}-linux-${ZIG_VER}"
TARBALL="${DIST}.tar.xz"
ARCHIVE="${CVC_BUILD_DIR}/${TARBALL}"
EXPECTED="$(sha_for "${ARCH}")"
[ -n "${EXPECTED}" ] || { echo "No pinned sha256 for ${ARCH}-linux" >&2; exit 1; }

echo "Downloading ${BASE}/${TARBALL}..."
curl -fSL --retry 3 -o "${ARCHIVE}" "${BASE}/${TARBALL}"

ACTUAL="$(sha256sum < "${ARCHIVE}" | awk '{print $1}')"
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
