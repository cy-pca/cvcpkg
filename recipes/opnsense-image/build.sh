#!/usr/bin/env bash
# recipes/opnsense-image/build.sh: stage the upstream OPNsense nano image as an image package.
#
#   1. download OPNsense-<v>-nano-amd64.img.bz2 and its .sig from pkg.opnsense.org
#   2. check the .bz2 against its pinned sha256, and the decompressed .img against its RSA
#      signature with the public key committed beside this script (itself pinned by sha256)
#   3. read the guest's version off the image and refuse a mismatch with recipe.yaml
#   4. convert to qcow2 and stage share/opnsense-image/ as docs/image-packages.md lays out
#
# The image is not modified: no config.xml, no key, no package is added.  It boots to
# OPNsense's factory defaults, and README-import.md covers first-boot configuration.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
: "${CVC_BUILD_DIR:?CVC_BUILD_DIR must be set}"
RECIPE_DIR="$(cd "$(dirname "$0")" && pwd)"

# ── 0. Pins ─────────────────────────────────────────────────────────────
OPNSENSE_VERSION=26.7
OPNSENSE_FLAVOR=nano
OPNSENSE_ARCH=amd64          # upstream's name; the guest axis below is x86_64
IMG_NAME="OPNsense-${OPNSENSE_VERSION}-${OPNSENSE_FLAVOR}-${OPNSENSE_ARCH}.img"
BASE_URL="https://pkg.opnsense.org/releases/${OPNSENSE_VERSION}"
# From OPNsense-26.7-checksums-amd64.sha256 (whose own signature verifies against the key
# below), and the same value is in the release announcement, github.com/opnsense/changelog
# community/26.7/26.7.
BZ2_SHA256=28d5e2f37e40d87468a924e3006ef10e2ddc6de485b85333d9e3958c84d0cb9d
# The 26.7 series' signing key, committed here as served by pkg.opnsense.org
# (releases/26.7/OPNsense-26.7.pub) and byte-identical to the key in that announcement.
PUBKEY_FILE="${RECIPE_DIR}/OPNsense-26.7.pub"
PUBKEY_SHA256=9f3b76ffef38fb6405595038b324b61043c9a2c375ae5c151d628508e9a845ce
# 2026-07-15T00:00:00Z, the release date: creation_date in the Incus metadata and the mtime
# inside its tarball, so the bundle does not change from one build to the next.
RELEASE_EPOCH=1784073600

# The package must name the guest it ships: recipe.yaml's upstream_version is the same
# release as the pin above, and step 3 checks the image agrees with both.
_uv_declared="$(sed -n 's/^[[:space:]]*upstream_version:[[:space:]]*"\{0,1\}\([^"#[:space:]]\{1,\}\).*/\1/p' \
                "${RECIPE_DIR}/recipe.yaml" | head -1)"
if [[ "${_uv_declared}" != "${OPNSENSE_VERSION}" ]]; then
    echo "ERROR: recipe.yaml upstream_version is '${_uv_declared}' but build.sh pins" >&2
    echo "       OPNsense ${OPNSENSE_VERSION}. Change both (and the sha256 and key pins)." >&2
    exit 1
fi

_missing=()
for _tool in curl bzip2 openssl qemu-img sha256sum tar xz grep od; do
    command -v "${_tool}" >/dev/null 2>&1 || _missing+=("${_tool}")
done
if (( ${#_missing[@]} )); then
    echo "ERROR: missing on this builder: ${_missing[*]} (qemu-img is in qemu-utils)" >&2
    exit 1
fi

WORK="${CVC_BUILD_DIR}/opnsense-image"
mkdir -p "${WORK}"

sha256_of() { sha256sum <"$1" | awk '{print $1}'; }

# ── 1. Download ─────────────────────────────────────────────────────────
# 468 MiB from one server: retry, and resume a cut-off transfer where it stopped.
for _f in "${IMG_NAME}.bz2" "${IMG_NAME}.sig"; do
    echo "cvcpkg: fetching ${BASE_URL}/${_f}"
    curl -fsSL --retry 5 --retry-delay 5 --retry-all-errors -C - -o "${WORK}/${_f}" "${BASE_URL}/${_f}"
done

# ── 2. Checksum and signature ───────────────────────────────────────────
_got="$(sha256_of "${WORK}/${IMG_NAME}.bz2")"
if [[ "${_got}" != "${BZ2_SHA256}" ]]; then
    echo "ERROR: SHA256 mismatch for ${IMG_NAME}.bz2: expected ${BZ2_SHA256}, got ${_got}" >&2
    exit 1
fi
echo "cvcpkg: ${IMG_NAME}.bz2 sha256 ok (${BZ2_SHA256})"

_got="$(sha256_of "${PUBKEY_FILE}")"
if [[ "${_got}" != "${PUBKEY_SHA256}" ]]; then
    echo "ERROR: ${PUBKEY_FILE##*/} is not the pinned key: expected ${PUBKEY_SHA256}, got ${_got}" >&2
    exit 1
fi

# The signature covers the UNCOMPRESSED image (upstream's .sig is named after the .img, and a
# check against the .bz2 fails), so decompress first.  lbzip2/pbzip2 decompress in parallel
# when the builder has one; the output is the same bytes either way.
_bunzip=bzip2
for _alt in lbzip2 pbzip2; do
    command -v "${_alt}" >/dev/null 2>&1 && { _bunzip="${_alt}"; break; }
done
echo "cvcpkg: decompressing with ${_bunzip}"
"${_bunzip}" -dc "${WORK}/${IMG_NAME}.bz2" >"${WORK}/${IMG_NAME}"
rm -f "${WORK}/${IMG_NAME}.bz2"

openssl base64 -d -in "${WORK}/${IMG_NAME}.sig" -out "${WORK}/${IMG_NAME}.sig.bin"
if ! openssl dgst -sha256 -verify "${PUBKEY_FILE}" -signature "${WORK}/${IMG_NAME}.sig.bin" \
        "${WORK}/${IMG_NAME}"; then
    echo "ERROR: ${IMG_NAME} does not verify against ${PUBKEY_FILE##*/}" >&2
    exit 1
fi

# ── 3. What the image says it is ────────────────────────────────────────
# /usr/local/opnsense/version/core is a small JSON file in the guest's UFS root; its
# product_version and product_hash (the opnsense/core commit, what `opnsense-version -H`
# prints) are read straight off the raw image, as exactly one distinct value each.  The
# image is not mounted: that needs root, and a Linux UFS driver.
_core_field() {  # _core_field <key> -> its distinct values, one per line (none: empty)
    { LC_ALL=C grep -a -o "\"$1\": *\"[0-9A-Za-z.][^\"]*\"" "${WORK}/${IMG_NAME}" || true; } \
        | sed 's/.*: *"\(.*\)"/\1/' | sort -u
}
GUEST_VERSION="$(_core_field product_version)"
GUEST_BUILD="$(_core_field product_hash)"
if [[ "${GUEST_VERSION}" != "${OPNSENSE_VERSION}" ]]; then
    echo "ERROR: the image's product_version is '${GUEST_VERSION//$'\n'/, }', expected" >&2
    echo "       ${OPNSENSE_VERSION}: this is not the release the recipe names." >&2
    exit 1
fi
if [[ ! "${GUEST_BUILD}" =~ ^[0-9a-f]{7,40}$ ]]; then
    echo "ERROR: could not read one product_hash off the image (got '${GUEST_BUILD//$'\n'/, }')" >&2
    exit 1
fi
echo "cvcpkg: image is OPNsense ${GUEST_VERSION}, opnsense/core ${GUEST_BUILD}"

# boot.firmware: bios below was MEASURED (UEFI finds nothing to boot), and it holds because the
# disk has no EFI system partition: a whole-disk BSD label behind a fake MBR, no GPT.  If a
# later image gains a GPT or an EFI partition, that measurement is stale, so stop here.
_mbr_types=()
for _i in 0 1 2 3; do
    _mbr_types+=("$(od -An -tx1 -j $((446 + 16 * _i + 4)) -N1 "${WORK}/${IMG_NAME}" | tr -d ' \n')")
done
# "EFI PART" at LBA 1 is a GPT header.  Hex, because the bytes there are binary on this image.
_lba1="$(od -An -tx1 -j 512 -N 8 "${WORK}/${IMG_NAME}" | tr -d ' \n')"
_efi=""
for _t in ${_mbr_types[@]+"${_mbr_types[@]}"}; do [[ "${_t}" == ee || "${_t}" == ef ]] && _efi=1; done
if [[ "${_lba1}" == 4546492050415254 || -n "${_efi}" ]]; then
    echo "ERROR: ${IMG_NAME} now has a GPT or an EFI partition (MBR types ${_mbr_types[*]});" >&2
    echo "       re-measure boot.firmware under Incus before shipping it as 'bios'." >&2
    exit 1
fi
echo "cvcpkg: no GPT and no EFI partition (MBR types ${_mbr_types[*]}): BIOS boot only"

# ── 4. Stage share/<package-name>/ ──────────────────────────────────────
# The directory is the package name, taken from the recipe directory and checked against
# recipe.yaml, so the two cannot drift apart.
PKG_NAME="$(basename "${RECIPE_DIR}")"
RECIPE_NAME="$(sed -n 's/^[[:space:]]*name:[[:space:]]*\([A-Za-z0-9._-]\{1,\}\).*/\1/p' \
                   "${RECIPE_DIR}/recipe.yaml" | head -1)"
[[ "${RECIPE_NAME}" == "${PKG_NAME}" ]] || {
    echo "recipe.yaml name '${RECIPE_NAME}' != recipe dir '${PKG_NAME}'" >&2; exit 1; }
IMGDIR="${CVC_INSTALL_DIR}/share/${PKG_NAME}"
mkdir -p "${IMGDIR}/incus"

DISK_FILE=disk.qcow2
DOCS_FILE=README.md
INCUS_META=incus/metadata.tar.xz
CHECKSUMS_FILE=SHA256SUMS

# POLICY and MEASURED constants: the values that cannot be read off the artifact.  Everything
# else in image.yaml is derived.  The measurements are in recipe.yaml's notes.
BOOT_FIRMWARE=bios          # MEASURED: no EFI partition; Incus needs security.csm=true.
BOOT_DISK_BUS=virtio-scsi   # MEASURED: Incus's default; virtio-blk and nvme boot too.
BOOT_NET_MODEL=virtio-net   # MEASURED: FreeBSD's vtnet; first NIC LAN, second WAN.
BOOT_CONSOLE=serial         # GUEST FACT: nano is the serial image (uart0, 115200).
BOOT_SECUREBOOT=false       # GUEST FACT: legacy BIOS boot; not signed for secure boot.
BOOT_CPU_MIN=2              # POLICY: OPNsense's documented minimum, a dual-core CPU.
BOOT_MEMORY_MIN_MIB=3072    # POLICY: OPNsense's documented minimum, 3 GB.
IMG_GUEST_OS=opnsense
IMG_GUEST_ARCH=x86_64       # the guest axis; upstream calls it amd64
IMG_VARIANT="${OPNSENSE_FLAVOR}"
IMG_WRITABLE=false          # ADVISORY: boot an overlay or an imported copy, not the master.

# Plain qcow2, no compression: qemu-img writes the same bytes for the same input, so the
# bundle is reproducible for a given qemu-img version (compressed clusters would depend on
# the zlib build too); the bundle's own archive compresses it.
QEMU_IMG_VERSION="$(qemu-img --version | head -1)"
qemu-img convert -f raw -O qcow2 "${WORK}/${IMG_NAME}" "${IMGDIR}/${DISK_FILE}"
rm -f "${WORK}/${IMG_NAME}"

# Format and virtual size are read back off the produced file, not asserted.  From the plain
# output, whose top-level lines start in column 0 (the child node's are indented; its "format"
# is "file" and its size the file's length, which a JSON grep picks up first).
QEMU_IMG_INFO="$(qemu-img info "${IMGDIR}/${DISK_FILE}")"
DISK_FORMAT="$(printf '%s\n' "${QEMU_IMG_INFO}" | sed -n 's/^file format: *//p' | head -1)"
DISK_VIRTUAL_SIZE="$(printf '%s\n' "${QEMU_IMG_INFO}" \
                     | sed -n 's/^virtual size: .*(\([0-9]\{1,\}\) bytes).*/\1/p' | head -1)"
[[ "${DISK_FORMAT}" == "qcow2" ]] || {
    echo "qemu-img reports format '${DISK_FORMAT}' for ${DISK_FILE}, expected qcow2" >&2; exit 1; }
[[ "${DISK_VIRTUAL_SIZE}" =~ ^[0-9]+$ ]] || {
    echo "could not read virtual-size from qemu-img info" >&2; exit 1; }
# DERIVED: ceil(virtual size / 1 GiB), the smallest root volume a hypervisor will accept.
DISK_MIN_GIB=$(( (DISK_VIRTUAL_SIZE + 1073741823) / 1073741824 ))
DISK_SHA256="$(sha256_of "${IMGDIR}/${DISK_FILE}")"

IMG_VERSION="${CVC_FULL_VERSION:-}"
if [[ -z "${IMG_VERSION}" ]]; then
    _rv="$(sed -n 's/^[[:space:]]*cvc_revision:[[:space:]]*\([0-9]\{1,\}\).*/\1/p' \
                "${RECIPE_DIR}/recipe.yaml" | head -1)"
    [[ -n "${_rv}" ]] || { echo "CVC_FULL_VERSION unset and no cvc_revision in recipe.yaml" >&2; exit 1; }
    IMG_VERSION="${OPNSENSE_VERSION}+cvc.${_rv}"
    echo "NOTE: CVC_FULL_VERSION unset; composed ${IMG_VERSION} from recipe.yaml" >&2
fi

install -m 0644 "${RECIPE_DIR}/README-import.md" "${IMGDIR}/${DOCS_FILE}"

# Incus/LXD metadata.  `incus image import` takes the TARBALL.  requirements.secureboot=false
# makes Incus refuse to start the VM with secure boot on, with a message that says why; Incus
# has no requirement key for CSM, so security.csm=true is the operator's (README.md, image.env).
cat >"${IMGDIR}/incus/metadata.yaml" <<META
architecture: ${IMG_GUEST_ARCH}
creation_date: ${RELEASE_EPOCH}
properties:
  description: OPNsense ${OPNSENSE_VERSION} ${IMG_VARIANT} (${OPNSENSE_ARCH}), factory defaults
  os: OPNsense
  release: "${OPNSENSE_VERSION}"
  variant: ${IMG_VARIANT}
  architecture: ${IMG_GUEST_ARCH}
  type: virtual-machine
  requirements.secureboot: "false"
META
chmod 0644 "${IMGDIR}/incus/metadata.yaml"
# Reproducible tarball: fixed mtime, owner, order and mode, and single-threaded xz (its
# multi-threaded output depends on the thread count).
tar --sort=name --mtime="@${RELEASE_EPOCH}" --owner=0 --group=0 --numeric-owner \
    --mode=0644 --format=gnu -C "${IMGDIR}/incus" -cf - metadata.yaml \
    | xz -9 -T1 -c >"${IMGDIR}/${INCUS_META}"

cat >"${IMGDIR}/image.yaml" <<YAML
# Generated by recipes/opnsense-image/build.sh — do not edit.
# disk.qcow2 written by ${QEMU_IMG_VERSION}.
schema_version: 1
image:
  package: ${PKG_NAME}
  version: ${IMG_VERSION}
  guest_os: ${IMG_GUEST_OS}
  guest_arch: ${IMG_GUEST_ARCH}
  guest_release: "${GUEST_VERSION}"
  # The opnsense/core commit the image was cut from, as \`opnsense-version -H\` prints it;
  # read off the image's /usr/local/opnsense/version/core.
  guest_build: "${GUEST_BUILD}"
  variant: ${IMG_VARIANT}
disks:
  # file/format/virtual_size_bytes/sha256 are read back off the staged file.
  - file: ${DISK_FILE}
    format: ${DISK_FORMAT}
    role: root
    virtual_size_bytes: ${DISK_VIRTUAL_SIZE}
    sha256: "${DISK_SHA256}"
boot:
  # Legacy BIOS.  The disk has no EFI system partition, so UEFI (Incus's default, OVMF)
  # finds nothing to boot.  Under Incus: security.csm=true and security.secureboot=false.
  firmware: ${BOOT_FIRMWARE}
  # Any bus works (root is mounted by UFS label); this is Incus's default.
  disk_bus: ${BOOT_DISK_BUS}
  # First NIC: LAN, 192.168.1.1/24 with a DHCP server.  Second NIC: WAN, DHCP client.
  # Do not put the first NIC on a bridge other machines get their leases from.
  net_model: ${BOOT_NET_MODEL}
  # The admin channel: uart0, 115200 8N1 (\`incus console <vm>\`).
  console: ${BOOT_CONSOLE}
  secureboot: ${BOOT_SECUREBOOT}
  # POLICY. UNITS: vCPUs.  OPNsense's documented minimum.
  cpu_min: ${BOOT_CPU_MIN}
  # POLICY. UNITS: MiB.  OPNsense's documented minimum.
  memory_min_mib: ${BOOT_MEMORY_MIN_MIB}
  # DERIVED. UNITS: GiB.  ceil(virtual_size_bytes / 1 GiB), the hypervisor's floor.  The
  # guest grows its root file system to fill a larger volume on first boot, so give it more
  # (OPNsense documents 4 GB as the minimum, more for logs and packages).
  disk_min_gib: ${DISK_MIN_GIB}
access:
  # No ssh_user: SSH is off in OPNsense's factory config.  The console login is root, with
  # the factory password 'opnsense'; change it at first login.
  ssh_pubkey_baked: false
importers:
  incus: ${INCUS_META}
  lxd: ${INCUS_META}
# ADVISORY: booting this file in place mutates it and breaks \`cvcpkg image verify\`.
# Import it (incus image import copies it) or boot an overlay:
#   qemu-img create -f qcow2 -F qcow2 -b ${DISK_FILE} overlay.qcow2
writable: ${IMG_WRITABLE}
docs: ${DOCS_FILE}
YAML

# The same facts for /bin/sh consumers, keyed as cvcpkg.images.env_map keys them.
cat >"${IMGDIR}/image.env" <<ENV
# Generated by recipes/opnsense-image/build.sh — do not edit.
# Paths are relative to this file's directory:
#   cd \$PREFIX/share/${PKG_NAME} && . ./image.env
CVCPKG_IMAGE_NAME=${PKG_NAME}
CVCPKG_IMAGE_VERSION=${IMG_VERSION}
CVCPKG_IMAGE_DISK=${DISK_FILE}
CVCPKG_IMAGE_DISK_FORMAT=${DISK_FORMAT}
CVCPKG_IMAGE_DISK_BUS=${BOOT_DISK_BUS}
CVCPKG_IMAGE_FIRMWARE=${BOOT_FIRMWARE}
CVCPKG_IMAGE_NET_MODEL=${BOOT_NET_MODEL}
CVCPKG_IMAGE_CONSOLE=${BOOT_CONSOLE}
CVCPKG_IMAGE_SECUREBOOT=${BOOT_SECUREBOOT}
CVCPKG_IMAGE_CPU_MIN=${BOOT_CPU_MIN}
CVCPKG_IMAGE_MEMORY_MIN_MIB=${BOOT_MEMORY_MIN_MIB}
CVCPKG_IMAGE_DISK_MIN_GIB=${DISK_MIN_GIB}
# CVCPKG_IMAGE_SSH_USER unset: SSH is off in OPNsense's factory config.
CVCPKG_IMAGE_GUEST_OS=${IMG_GUEST_OS}
CVCPKG_IMAGE_GUEST_ARCH=${IMG_GUEST_ARCH}
CVCPKG_IMAGE_GUEST_RELEASE=${GUEST_VERSION}
CVCPKG_IMAGE_VARIANT=${IMG_VARIANT}
CVCPKG_IMAGE_WRITABLE=${IMG_WRITABLE}
CVCPKG_IMAGE_INCUS_METADATA=${INCUS_META}
CVCPKG_IMAGE_LXD_METADATA=${INCUS_META}
CVCPKG_IMAGE_DOCS=${DOCS_FILE}
CVCPKG_IMAGE_CHECKSUMS=${CHECKSUMS_FILE}
ENV

( cd "${IMGDIR}" && {
    printf '%s  %s\n' "${DISK_SHA256}" "${DISK_FILE}"
    sha256sum "${DOCS_FILE}" image.yaml image.env incus/metadata.yaml "${INCUS_META}"
  } >"${CHECKSUMS_FILE}" )
chmod 0644 "${IMGDIR}"/*.yaml "${IMGDIR}/image.env" "${IMGDIR}/${CHECKSUMS_FILE}" \
           "${IMGDIR}/${DISK_FILE}" "${IMGDIR}/${INCUS_META}"

echo "cvcpkg: OPNsense ${GUEST_VERSION} (${IMG_VARIANT}, core ${GUEST_BUILD}) staged to ${IMGDIR}:"
ls -l "${IMGDIR}" "${IMGDIR}/incus"
( cd "${IMGDIR}" && sha256sum -c "${CHECKSUMS_FILE}" )
