# opnsense-libfontenc-src: provenance

The upstream source files of `x11-fonts/libfontenc` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/x11-fonts/libfontenc) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xorg/lib/libfontenc-1.1.9.tar.xz` | `9d8392705cb10803d5fe1d27d236cbab3f664e26841ce01916bbbe430cf273e2` | 280,828 |

Ports built from these files: `x11-fonts/libfontenc`.

Packages: libfontenc 1.1.9. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
