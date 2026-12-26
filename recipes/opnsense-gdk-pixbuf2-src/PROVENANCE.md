# opnsense-gdk-pixbuf2-src: provenance

The upstream source files of `graphics/gdk-pixbuf2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/gdk-pixbuf2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gnome/gdk-pixbuf-2.44.1.tar.xz` | `4eec84cfc55979045b3e0fca72c3cc081d556952ad33b30c7d29c0474db48a28` | 6,538,636 |

Ports built from these files: `graphics/gdk-pixbuf2`.

Packages: gdk-pixbuf2 2.44.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
