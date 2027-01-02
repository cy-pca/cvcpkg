# OPNsense 26.7 nano, rebuilt from source and compared with Deciso's image

On 2026-12-22, OPNsense 26.7's nano image was rebuilt from the sources in
`opnsense-sources` (docs/opnsense-sources.md) and compared, file by file, with the image
Deciso publishes (`opnsense-nano`, sha256 `28d5e2f3…cb9d` compressed).

**Result.** The two images have:
- the same packages at the same versions;
- the same FreeBSD base system and kernel, byte for byte;
- the same symlinks, permissions and owners.

85% of their files are byte-identical. Every other difference traced is either something
the build stamps into a file (the date, the build host's name, its kernel version) or
randomness by design, with one exception: one library made a different build-time choice
(details below). The rebuilt image boots under Incus exactly as Deciso's does.

The images' own sha256s differ (Deciso's `c376b498…`, ours `f45c0c5c…`); a byte-identical
image was never possible, as the next section shows.

## How it was built

| | |
|---|---|
| **Host** | An Incus VM on prettyhatemachine: FreeBSD 15.1-RELEASE, FreeBSD's official VM image (sha256 `25ad16e9…dae5`), 8 vCPU, 16 GiB RAM. |
| **Build system** | opnsense/tools at its `26.7` tag. `make update-core,plugins,ports,src VERSION=26.7` put opnsense/core, plugins, ports and src at exactly the 26.7 commits recorded in `opnsense-sources` (checked with `git rev-parse`). |
| **Host prerequisite** | The host's `pkg` must be OPNsense's 2.3.1 (`ports-mgmt/pkg` from opnsense/ports), not FreeBSD's 2.9, or tools refuses to run the ports step. |
| **Sources** | All 2,685 distfiles came from the verified `opnsense-sources` corpus. The build jail fetched nothing. |
| **Steps** | `make base` (1 h 53 m), `make kernel` (10.5 min). `make ports PORTSLIST=<the image's 168 origins>` (8.5 h, 352 packages). `make ports-git` for git: the core and plugins steps install it; it is not in the image (9 min). `make core PLUGINSLIST=none`: the nano image ships no plugins, and an entry with no plugin directory is skipped (4.5 min). `make nano PLUGINSLIST=none` (3 min). |

## What the comparison found

Both images were mounted read-only and compared by package list (`pkg -r … query`),
regular files (sha256), symlinks (target) and metadata (mode, owner, group).

| | Deciso | Rebuilt |
|---|---:|---:|
| Packages | 169 | 169, identical names, origins and versions |
| Regular files | 77,455 | 77,453 |
| Symlinks | 7,426 | 7,426, identical targets |

Of the 77,453 regular files in both images:
- **65,831 are byte-identical.** That includes every file in the FreeBSD base system and
  the kernel (`/bin`, `/sbin`, `/lib`, `/usr/bin`, `/usr/lib`, `/boot/kernel`, …).
- **10,981 Python bytecode files** differ only in their 16-byte header, which holds the
  source file's modification time. The code after it is identical in all of them.
- **570 man pages** differ only in their `.TH` line, which carries the date the page was
  generated.
- **31 other files** differ only by stamps once build dates, times, host names and the
  build host's `uname` are masked. Examples: `libcrypto`'s "built on" date, OpenLDAP,
  zip, Hyperscan, NSPR.
- **Of the remaining 40:**
  - by design: `/entropy` and `/boot/entropy` (random seeds); `pkg`'s database (install
    times); PHP PEAR's registry (install times); `sasldb2.db` (a random secret made at
    install);
  - stamps in formats the mask missed, checked by eye: ntp's build banners; php's and
    Perl's record of the build host (`opnsense-build-v3000`, `.deciso.com`, against our
    `freebsd`, `.incus`); `libpsl`, which embeds its compile time by design;
  - `/usr/local/opnsense/version/{base,kernel}.{hash,mtree,size}`, which describe the
    signed sets. Deciso's `base.hash` records the src commit `12334a596`; ours is empty.
  - **one genuine build-environment difference:** `libboost_locale` binds libc's iconv as
    `__bsd_iconv` in Deciso's build and `__bsd___iconv` in ours. Both resolve to the same
    libc function.
- **Only in Deciso's image:** `base.mtree.sig` and `kernel.mtree.sig`, Deciso's signatures
  over the base and kernel sets. Our build had no signing key.

**What the stamps say about Deciso's build.** The image's packages were built around
2026-07-06, on a host named `opnsense-build-v3000` in `.deciso.com`, whose own kernel was
FreeBSD 15.1-RC3 (php records the build host's `uname`). The image itself was assembled
on 2026-07-13. That fits the one real difference: Deciso built the packages in a slightly
earlier environment than the final 26.7 base.

## Boot

The rebuilt image was booted under Incus 7.8 the same way as `opnsense-image`'s VM test:
SeaBIOS (`security.csm=true`), one NIC on no bridge. Its serial console showed, in order:
- `FreeBSD 15.1-RELEASE-p1 stable/26.7-n283674-12334a596709`, the same kernel ident as
  Deciso's;
- `Root file system: /dev/ufs/OPNsense_Nano`;
- `*** OPNsense.internal: OPNsense 26.7 (amd64) ***`;
- `LAN (vtnet0) -> v4: 192.168.1.1/24`;
- the `ttyu0` login prompt, 61 s after start.

## Reproducing it

1. Set up a FreeBSD 15.1 host (an Incus VM works; tools wants root, at least 40 GB of disk
   and 8 GB of RAM).
2. Install OPNsense's `pkg`.
3. `git clone https://github.com/opnsense/tools /usr/tools && git -C /usr/tools checkout 26.7`.
4. `make update-core,plugins,ports,src VERSION=26.7`.
5. Install `opnsense-sources` and copy the distfiles into `/usr/ports/distfiles`. Six of
   them (five GitHub patches and one archive) can no longer be fetched as published;
   see docs/opnsense-sources.md.
6. Run the steps above.
