# opnsense-libxscrnsaver-src: provenance

The upstream source files of `x11/libXScrnSaver` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/libXScrnSaver) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/libXScrnSaver-1.2.4.tar.xz` | `75cd2859f38e207a090cac980d76bc71e9da99d48d09703584e00585abc920fe` | 264,384 |

Ports built from these files: `x11/libXScrnSaver`.

Packages: libXScrnSaver 1.2.4_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
