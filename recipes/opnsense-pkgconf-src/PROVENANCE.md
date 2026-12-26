# opnsense-pkgconf-src: provenance

The upstream source files of `devel/pkgconf` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/pkgconf) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pkgconf-2.4.3.tar.xz` | `51203d99ed573fa7344bf07ca626f10c7cc094e0846ac4aa0023bd0c83c25a41` | 321,352 |

Ports built from these files: `devel/pkgconf`.

Packages: pkgconf 2.4.3_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
