# opnsense-libxslt-src: provenance

The upstream source files of `textproc/libxslt` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/libxslt) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gnome/libxslt-1.1.45.tar.xz` | `9acfe68419c4d06a45c550321b3212762d92f41465062ca4ea19e632ee5d216e` | 1,519,992 |

Ports built from these files: `textproc/libxslt`.

Packages: libxslt 1.1.45. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
