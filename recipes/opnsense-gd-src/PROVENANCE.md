# opnsense-gd-src: provenance

The upstream source files of `graphics/gd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/gd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libgd-2.3.3.tar.xz` | `3fe822ece20796060af63b7c60acb151e5844204d289da0ce08f8fdf131e5a61` | 2,809,056 |

Ports built from these files: `graphics/gd`.

Packages: libgd 2.3.3_13,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
