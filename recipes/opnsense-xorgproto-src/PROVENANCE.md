# opnsense-xorgproto-src: provenance

The upstream source files of `x11/xorgproto` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/xorgproto) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorgproto-2025.1.tar.xz` | `56898c716c0578df8a2d828c9c3e5c528277705c0484381a81960fe1a67668e8` | 766,932 |

Ports built from these files: `x11/xorgproto`.

Packages: xorgproto 2025.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
