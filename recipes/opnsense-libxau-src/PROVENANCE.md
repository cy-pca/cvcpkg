# opnsense-libxau-src: provenance

The upstream source files of `x11/libXau` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11/libXau) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/libXau-1.0.12.tar.xz` | `74d0e4dfa3d39ad8939e99bda37f5967aba528211076828464d2777d477fc0fb` | 282,624 |

Ports built from these files: `x11/libXau`.

Packages: libXau 1.0.12. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
