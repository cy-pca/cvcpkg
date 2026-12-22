# opnsense-libx11-src: provenance

The upstream source files of `x11/libX11` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/libX11) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/libX11-1.8.13.tar.xz` | `69606f485c2c07c14ef64f75b7bb326d48587af33795d9ab3e607c0b5f94f11c` | 1,803,464 |

Ports built from these files: `x11/libX11`.

Packages: libX11 1.8.13_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
