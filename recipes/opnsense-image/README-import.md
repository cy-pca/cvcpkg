# opnsense-image: OPNsense 26.7 nano (amd64)

The upstream OPNsense 26.7 "nano" image, unmodified: the preinstalled
serial-console disk Deciso publishes at
<https://pkg.opnsense.org/releases/26.7/>, converted to qcow2. Nothing is
added to it: no `config.xml`, no SSH key, no package. It boots to OPNsense's
factory defaults, and this guide covers giving it a site's configuration on
first boot.

The facts a provisioning script needs (firmware, disk bus, sizes) are in
`image.yaml` and `image.env` beside this file. Read them from there
(`cvcpkg image env opnsense-image`) rather than from this prose.

## Status

Checked on prettyhatemachine (Ubuntu 24.04, Incus 7.8, Xeon E5-2650 v2,
HDD-backed btrfs pool) on 2026-12-21:

- **Boots under Incus with legacy BIOS.** The recipe's own VM test passed on
  two clean builds, whose outputs are byte-identical: SeaBIOS
  (`security.csm=true`), a virtio-scsi root and one isolated virtio NIC, and
  the serial console showed the root file system, the `OPNsense 26.7 (amd64)`
  banner, `LAN (vtnet0) -> v4: 192.168.1.1/24` and the login prompt about 60
  seconds after start.
- **UEFI does not boot it** (Incus's default firmware). virtio-blk and nvme
  roots boot as well as virtio-scsi.
- **First-boot import works** as described below, from an ISO attached as
  `cd0`: the imported hostname and LAN address (10.253.0.1/24) took effect,
  the web GUI's login page answered at `https://10.253.0.1/` from the host on
  the LAN bridge, SSH stayed closed, and the configuration survived a clean
  shutdown and start.
- **Not checked:** other hypervisors (QEMU on its own, Proxmox, libvirt) and
  LXD; the FAT and UFS carriers for the importer; the console menu (no login
  was made); firmware updates.

## What it boots to

| | |
|---|---|
| Firmware | **Legacy BIOS.** The disk has no EFI system partition, so UEFI finds nothing to boot. Under Incus: `security.csm=true`, `security.secureboot=false`. |
| Disk bus | Any. Root is mounted by its UFS label. virtio-scsi (Incus's default), virtio-blk and nvme all boot. |
| NICs | virtio-net, seen as `vtnet0`, `vtnet1`, ... On first boot OPNsense waits 7 seconds for a key, then makes the **first NIC LAN** (192.168.1.1/24, with a DHCP server on it) and the **second WAN** (DHCP client). |
| Console | Serial, `uart0` at 115200 8N1 (`ttyu0`); VGA is a secondary console. |
| Login | `root`, password `opnsense` (the factory default; change it at first login). SSH is off. |
| Web GUI | `https://<LAN address>/`, on LAN only. |
| Disk | 3 GiB image. The root file system grows to fill a bigger volume on first boot; OPNsense documents 4 GB as its minimum and more for logs and packages. |
| CPU / RAM | OPNsense's documented minimum: 2 cores, 3 GB. |

**Mind the first NIC.** It serves DHCP. Do not attach it to a bridge that
other machines get their leases from (for example Incus's default
`incusbr0`): give it its own LAN bridge, or assign the interfaces from the
console before it is connected.

## Import and boot under Incus

```sh
cvcpkg install opnsense-image
cvcpkg image verify opnsense-image
eval "$(cvcpkg image env opnsense-image)"

incus image import \
    "$(cvcpkg image path opnsense-image --role incus-metadata)" \
    "$(cvcpkg image path opnsense-image)" --alias opnsense-26.7

incus init opnsense-26.7 fw --vm \
    -c limits.cpu="$CVCPKG_IMAGE_CPU_MIN" \
    -c limits.memory="${CVCPKG_IMAGE_MEMORY_MIN_MIB}MiB" \
    -c security.csm=true -c security.secureboot=false \
    -d root,size=16GiB

# First NIC = LAN, second NIC = WAN.  A device named like the profile's
# (eth0) replaces it.
incus config device add fw eth0 nic network=<lan-bridge>
incus config device add fw eth1 nic network=<wan-network>

incus start fw --console
```

Shut it down with `incus stop fw` (OPNsense powers off on the ACPI request, in
about 10 seconds here) rather than `--force`: once in testing, a forced stop a
couple of minutes after the first boot lost the configuration that boot had
just imported.

`incus image import` copies the disk into Incus's store, so the installed
`disk.qcow2` is never written and `cvcpkg image verify` keeps passing. Under
plain QEMU, boot an overlay instead:

```sh
qemu-img create -f qcow2 -F qcow2 -b "$(cvcpkg image path opnsense-image)" fw.qcow2
qemu-system-x86_64 -enable-kvm -machine q35 -smp 2 -m 3072 -nographic \
    -drive file=fw.qcow2,if=virtio -nic user,model=virtio-net-pci
```

(QEMU's default firmware is SeaBIOS, which is what this image needs. The QEMU
and Proxmox lines here were not tested for this package; Incus was.)

## First-boot configuration

The image carries no site configuration. Two ways to give it one:

### 1. The config importer, from an attached disk

On first boot only (while there is no `/conf/config.xml`), OPNsense offers its
configuration importer on the serial console:

```
Press any key to start the configuration importer: .......
```

Press a key within those 7 seconds and it lists the disks and asks:

```
Select device to import from (e.g. ada0) or leave blank to exit:
```

Give it the device holding `/conf/config.xml`. It restores `config.xml` (and
`/conf/backup`, `/conf/sshd` if present), then the boot carries on with that
configuration. The importer looks, in order, for: `<dev>s1a` (MBR UFS),
`<dev>p3` (GPT UFS), a ZFS pool, `<dev>s1` (MBR FAT), `<dev>p1` (GPT FAT), and
otherwise reads the whole device as ISO 9660. An encrypted `config.xml` (an
OPNsense backup with a password) asks for its password.

Under Incus an ISO is the simplest carrier; it attaches as `cd0`. (The ISO
route is the one tested here; the others are from the importer's source.)

```sh
mkdir -p cfg/conf && cp /path/to/config.xml cfg/conf/config.xml
genisoimage -quiet -r -o config.iso cfg        # or: xorriso -as mkisofs -r -o config.iso cfg
incus config device add fw cfg disk source="$PWD/config.iso"
incus start fw --console
#   press a key at "Press any key to start the configuration importer"
#   answer cd0 at "Select device to import from"
incus config device remove fw cfg              # afterwards
```

Two things the imported `config.xml` must carry:

- **The serial console.** The nano image's built-in default config sets it,
  and a `config.xml` exported from another OPNsense, or made from opnsense/core's
  generic `config.xml.sample`, may not. Without these lines in `<system>`, the
  console moves to VGA: in testing, the boot after the import never offered a
  login on the serial port. (System > Settings > Administration > Console sets
  the same thing from the GUI.)

  ```xml
  <primaryconsole>serial</primaryconsole>
  <secondaryconsole>video</secondaryconsole>
  <serialspeed>115200</serialspeed>
  ```

- **Interface names that match the VM's NICs** (`vtnet0`, `vtnet1`, ...), or
  OPNsense falls back to interface assignment.

A `config.xml` holds password hashes and keys: keep it and the ISO out of git
and out of any package, and delete the ISO once imported.

### 2. The serial console

Log in on the console as `root` / `opnsense`. The menu offers
`1) Assign interfaces`, `2) Set interface IP address` (LAN address, DHCP
range), `3) Reset the root password` and `8) Shell`. Then finish in the web
GUI at `https://<LAN address>/`, whose wizard runs on first login. SSH is
enabled under System > Settings > Administration.

## After first boot

- Change the root password.
- Update. OPNsense publishes images only at major releases; the 26.7.x point
  releases are firmware updates (console option 12, or System > Firmware in
  the GUI). Its README says to update immediately after installing.

## Provenance

OPNsense is built, signed and published by **Deciso B.V.**, the Dutch company
that started it in 2014 as a fork of pfSense and still leads its development;
it holds OPNsense's copyright and trademark. This package is Deciso's 26.7
nano image, unmodified.

The image was built by opnsense/tools (`make nano`) from these repositories,
each at its `26.7` tag. The first two are also read off the image itself:
core's commit from `/usr/local/opnsense/version/core` (this package's
`guest_build`), src's from the kernel's ident,
`FreeBSD 15.1-RELEASE-p1 stable/26.7-n283674-12334a596709`.

| Repository | Commit |
|---|---|
| [opnsense/core](https://github.com/opnsense/core/tree/26.7) | `821598263289e177b40971600f06f5a91d9faef3` |
| [opnsense/src](https://github.com/opnsense/src/tree/26.7) (FreeBSD 15.1 base and kernel) | `12334a596709d195acb73f0f069da82c570a3d84` |
| [opnsense/ports](https://github.com/opnsense/ports/tree/26.7) (third-party packages; each port's `distinfo` pins its upstream sources) | `77a853b157a3afb62db0d28200894f072d0f7c95` |
| [opnsense/plugins](https://github.com/opnsense/plugins/tree/26.7) | `db3b854ab7e431061d911b887e6d7f1551b5a8f4` |
| [opnsense/tools](https://github.com/opnsense/tools/tree/26.7) (the build system; `config/26.7/`) | `c1f4bcd493064132bd3efa8e0ebc8143de49d4ea` |

What was checked when this package was built:

- `OPNsense-26.7-nano-amd64.img.bz2` (490,849,116 bytes), sha256
  `28d5e2f37e40d87468a924e3006ef10e2ddc6de485b85333d9e3958c84d0cb9d`, as listed
  in `OPNsense-26.7-checksums-amd64.sha256` and in the release announcement
  (github.com/opnsense/changelog, `community/26.7/26.7`).
- The RSA signature `OPNsense-26.7-nano-amd64.img.sig` covers the
  uncompressed image and was checked at build time against the 26.7 public key
  (`OPNsense-26.7.pub`, sha256
  `9f3b76ffef38fb6405595038b324b61043c9a2c375ae5c151d628508e9a845ce`), the same
  key at pkg.opnsense.org and in that announcement. The `.pub.sig` upstream
  ships beside the key is a self-signature, so it proves nothing and is not
  used.
- `image.yaml`'s `guest_build` is the opnsense/core commit the image was cut
  from, read off the image.
- `disk.qcow2` is lossless: `qemu-img convert -f qcow2 -O raw disk.qcow2
  OPNsense-26.7-nano-amd64.img` gives back the upstream image byte for byte,
  so its signature can be checked again:

  ```sh
  openssl base64 -d -in OPNsense-26.7-nano-amd64.img.sig -out img.sig
  openssl dgst -sha256 -verify OPNsense-26.7.pub -signature img.sig OPNsense-26.7-nano-amd64.img
  ```

## Licence

OPNsense is BSD-2-Clause, as is most of the FreeBSD base beneath it. The image
is an aggregate that also carries third-party packages under their own
licences, GPL among them (OpenVPN, dnsmasq, strongSwan and others). Their
sources are published by the OPNsense project at <https://github.com/opnsense>
(`core`, `src`, `ports`, `plugins`). OPNsense is a registered trademark of
Deciso B.V.; this package redistributes the unmodified image.
