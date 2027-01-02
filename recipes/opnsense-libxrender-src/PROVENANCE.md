# opnsense-libxrender-src: provenance

The upstream source files of `x11/libXrender` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/libXrender) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/libXrender-0.9.12.tar.xz` | `b832128da48b39c8d608224481743403ad1691bf4e554e4be9c174df171d1b97` | 310,432 |

Ports built from these files: `x11/libXrender`.

Packages: libXrender 0.9.12. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
