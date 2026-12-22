#!/usr/bin/env bash
# recipes/opnsense-nano/build.sh: stage Deciso's OPNsense nano image files byte for byte.
#
# Downloads the image, its signature and the release's signed checksums file from
# pkg.opnsense.org, checks every one of them against the pins below and the signing key
# committed beside this script, and stages them unmodified in share/opnsense-nano/, so the
# staged .bz2 has exactly the sha256 Deciso publishes.  Nothing is converted: opnsense-image
# is the qcow2 of the same image.
#
# noarch (platform: any), like recipes/noaa-etopo-2022/build.sh: the files are the same
# everywhere, and nothing is compiled.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"
RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"

# ── Pins ────────────────────────────────────────────────────────────────
OPNSENSE_VERSION=26.7
BASE_URL="https://pkg.opnsense.org/releases/${OPNSENSE_VERSION}"
IMG="OPNsense-${OPNSENSE_VERSION}-nano-amd64.img"
SUMS="OPNsense-${OPNSENSE_VERSION}-checksums-amd64.sha256"
# From ${SUMS} and from the release announcement (github.com/opnsense/changelog,
# community/26.7/26.7).
BZ2_SHA256=28d5e2f37e40d87468a924e3006ef10e2ddc6de485b85333d9e3958c84d0cb9d
BZ2_BYTES=490849116
# The 26.7 series' signing key as served by pkg.opnsense.org, byte-identical to the key in
# that announcement.
PUBKEY_FILE="${RECIPE_DIR}/OPNsense-26.7.pub"
PUBKEY_SHA256=9f3b76ffef38fb6405595038b324b61043c9a2c375ae5c151d628508e9a845ce
# opnsense/core's LICENSE at the 26.7 tag (commit 821598263289e177b40971600f06f5a91d9faef3).
CORE_COMMIT=821598263289e177b40971600f06f5a91d9faef3
CORE_LICENSE_URL="https://raw.githubusercontent.com/opnsense/core/${CORE_COMMIT}/LICENSE"
CORE_LICENSE_SHA256=b617e36e0cee36fb3f0743a3de12324ea0f7f7964f8160d4b6df1f56bfdb925c

_uv_declared="$(sed -n 's/^[[:space:]]*upstream_version:[[:space:]]*"\{0,1\}\([^"#[:space:]]\{1,\}\).*/\1/p' \
                "${RECIPE_DIR}/recipe.yaml" | head -1)"
if [[ "${_uv_declared}" != "${OPNSENSE_VERSION}" ]]; then
    echo "ERROR: recipe.yaml upstream_version is '${_uv_declared}' but build.sh pins" >&2
    echo "       OPNsense ${OPNSENSE_VERSION}. Change both (and the sha256 and key pins)." >&2
    exit 1
fi

_missing=()
for _tool in curl bzip2 openssl sha256sum grep; do
    command -v "${_tool}" >/dev/null 2>&1 || _missing+=("${_tool}")
done
if (( ${#_missing[@]} )); then
    echo "ERROR: missing on this builder: ${_missing[*]}" >&2
    exit 1
fi

OUT="${CVC_INSTALL_DIR}/share/opnsense-nano"
LIC="${CVC_INSTALL_DIR}/share/licenses/opnsense-nano"
WORK="${CVC_BUILD_DIR}/opnsense-nano"
mkdir -p "${OUT}" "${LIC}" "${WORK}"

sha256_of() { sha256sum <"$1" | awk '{print $1}'; }
fetch() {  # fetch <url> <dest>: retry, and resume a cut-off transfer where it stopped
    curl -fsSL --retry 5 --retry-delay 5 --retry-all-errors -C - -o "$2" "$1"
}
verify_sig() {  # verify_sig <base64 .sig> <file>: RSA-SHA256 against the pinned key
    openssl base64 -d -in "$1" -out "${WORK}/sig.bin"
    openssl dgst -sha256 -verify "${PUBKEY_FILE}" -signature "${WORK}/sig.bin" "$2" >/dev/null
}

# ── The key ─────────────────────────────────────────────────────────────
_got="$(sha256_of "${PUBKEY_FILE}")"
if [[ "${_got}" != "${PUBKEY_SHA256}" ]]; then
    echo "ERROR: ${PUBKEY_FILE##*/} is not the pinned key: expected ${PUBKEY_SHA256}, got ${_got}" >&2
    exit 1
fi

# ── Download, straight into the package directory ───────────────────────
for _f in "${IMG}.bz2" "${IMG}.sig" "${SUMS}" "${SUMS}.sig"; do
    echo "cvcpkg: fetching ${BASE_URL}/${_f}"
    fetch "${BASE_URL}/${_f}" "${OUT}/${_f}"
done

# ── Checks ──────────────────────────────────────────────────────────────
_got="$(sha256_of "${OUT}/${IMG}.bz2")"
if [[ "${_got}" != "${BZ2_SHA256}" ]]; then
    echo "ERROR: SHA256 mismatch for ${IMG}.bz2: expected ${BZ2_SHA256}, got ${_got}" >&2
    exit 1
fi
_size="$(wc -c <"${OUT}/${IMG}.bz2" | tr -d ' ')"
[[ "${_size}" == "${BZ2_BYTES}" ]] || {
    echo "ERROR: ${IMG}.bz2 is ${_size} bytes, expected ${BZ2_BYTES}" >&2; exit 1; }
echo "cvcpkg: ${IMG}.bz2 sha256 ok (${BZ2_SHA256}, ${BZ2_BYTES} bytes)"

verify_sig "${OUT}/${SUMS}.sig" "${OUT}/${SUMS}" || {
    echo "ERROR: ${SUMS} does not verify against ${PUBKEY_FILE##*/}" >&2; exit 1; }
if ! grep -qxF "SHA256 (${IMG}.bz2) = ${BZ2_SHA256}" "${OUT}/${SUMS}"; then
    echo "ERROR: ${SUMS} does not list ${IMG}.bz2 with sha256 ${BZ2_SHA256}" >&2
    exit 1
fi
echo "cvcpkg: ${SUMS} signature ok, and it lists ${IMG}.bz2 with that sha256"

# The image signature covers the uncompressed image: decompress to a scratch file, verify,
# read the guest's own version file off it, and delete it.  lbzip2/pbzip2 decompress in
# parallel when the builder has one; the output is the same bytes either way.
_bunzip=bzip2
for _alt in lbzip2 pbzip2; do
    command -v "${_alt}" >/dev/null 2>&1 && { _bunzip="${_alt}"; break; }
done
"${_bunzip}" -dc "${OUT}/${IMG}.bz2" >"${WORK}/${IMG}"
verify_sig "${OUT}/${IMG}.sig" "${WORK}/${IMG}" || {
    echo "ERROR: ${IMG} does not verify against ${PUBKEY_FILE##*/}" >&2; exit 1; }
echo "cvcpkg: ${IMG} (uncompressed) signature ok"

# /usr/local/opnsense/version/core, read straight off the raw image (exactly one distinct
# value each); the image is not mounted.
_core_field() {
    { LC_ALL=C grep -a -o "\"$1\": *\"[0-9A-Za-z.][^\"]*\"" "${WORK}/${IMG}" || true; } \
        | sed 's/.*: *"\(.*\)"/\1/' | sort -u
}
GUEST_VERSION="$(_core_field product_version)"
GUEST_BUILD="$(_core_field product_hash)"
rm -f "${WORK}/${IMG}" "${WORK}/sig.bin"
if [[ "${GUEST_VERSION}" != "${OPNSENSE_VERSION}" ]]; then
    echo "ERROR: the image's product_version is '${GUEST_VERSION//$'\n'/, }', expected ${OPNSENSE_VERSION}" >&2
    exit 1
fi
if [[ "${CORE_COMMIT}" != "${GUEST_BUILD}"* || ! "${GUEST_BUILD}" =~ ^[0-9a-f]{7,40}$ ]]; then
    echo "ERROR: the image's product_hash '${GUEST_BUILD//$'\n'/, }' is not opnsense/core ${CORE_COMMIT}" >&2
    exit 1
fi
echo "cvcpkg: image is OPNsense ${GUEST_VERSION}, opnsense/core ${GUEST_BUILD}"

install -m 0644 "${PUBKEY_FILE}" "${OUT}/OPNsense-${OPNSENSE_VERSION}.pub"

# ── Licence texts ───────────────────────────────────────────────────────
fetch "${CORE_LICENSE_URL}" "${LIC}/LICENSE"
_got="$(sha256_of "${LIC}/LICENSE")"
if [[ "${_got}" != "${CORE_LICENSE_SHA256}" ]]; then
    echo "ERROR: opnsense/core LICENSE sha256 mismatch: expected ${CORE_LICENSE_SHA256}, got ${_got}" >&2
    exit 1
fi
cat >"${LIC}/NOTICE.md" <<'NOTE'
# opnsense-nano: licences

LICENSE beside this file is opnsense/core's, at the 26.7 tag
(commit 821598263289e177b40971600f06f5a91d9faef3): BSD-2-Clause.

The image is an aggregate. Beside OPNsense's own code it carries the FreeBSD 15.1 base
(mostly BSD-licensed; github.com/opnsense/src at 12334a596709d195acb73f0f069da82c570a3d84)
and third-party packages under their own licences, GPL among them (OpenVPN, dnsmasq,
strongSwan and others). Their sources are published by the OPNsense project at
https://github.com/opnsense (core, src, ports, plugins, tools), each at its 26.7 tag, and
each port's distinfo in opnsense/ports pins its upstream source files by sha256.

OPNsense is a registered trademark of Deciso B.V. This package redistributes Deciso's
release files unmodified.
NOTE

cat >"${OUT}/README.md" <<README
# opnsense-nano: OPNsense ${OPNSENSE_VERSION} nano image, as Deciso publishes it

Deciso B.V.'s release files, unmodified, from ${BASE_URL}/ :

| File | What |
|---|---|
| ${IMG}.bz2 | the nano image (preinstalled, serial console), bzip2-compressed, ${BZ2_BYTES} bytes |
| ${IMG}.sig | RSA-SHA256 signature of the UNCOMPRESSED image, base64 |
| ${SUMS} | Deciso's sha256 list for the 26.7 images |
| ${SUMS}.sig | its RSA-SHA256 signature, base64 |
| OPNsense-${OPNSENSE_VERSION}.pub | the 26.7 signing key |

Check them yourself, without trusting cvcpkg:

    sha256sum -c --ignore-missing ${SUMS}          # GNU coreutils reads its BSD-style lines
    openssl base64 -d -in ${SUMS}.sig -out sums.sig
    openssl dgst -sha256 -verify OPNsense-${OPNSENSE_VERSION}.pub -signature sums.sig ${SUMS}
    bzip2 -dk ${IMG}.bz2
    openssl base64 -d -in ${IMG}.sig -out img.sig
    openssl dgst -sha256 -verify OPNsense-${OPNSENSE_VERSION}.pub -signature img.sig ${IMG}

Cross-check the sha256 and the key against the release announcement,
https://github.com/opnsense/changelog/blob/master/community/26.7/26.7 , and the key
against https://pkg.opnsense.org/releases/26.7/OPNsense-26.7.pub .

This package's build checked all of the above, and that the image says it is OPNsense
${GUEST_VERSION} built from opnsense/core ${GUEST_BUILD} (its
/usr/local/opnsense/version/core). The image was built by opnsense/tools from
github.com/opnsense/{core,src,ports,plugins,tools}, each at its 26.7 tag.

To boot it under Incus or QEMU, install opnsense-image (the same image as qcow2), or
decompress this one and boot it with legacy BIOS (it has no EFI partition).
README
chmod 0644 "${OUT}"/* "${LIC}"/*

( cd "${OUT}" && sha256sum "${IMG}.bz2" "${IMG}.sig" "${SUMS}" "${SUMS}.sig" \
      "OPNsense-${OPNSENSE_VERSION}.pub" README.md >SHA256SUMS )
echo "cvcpkg: staged ${OUT}:"
ls -l "${OUT}" "${LIC}"
( cd "${OUT}" && sha256sum -c SHA256SUMS && sha256sum -c --ignore-missing "${SUMS}" )
