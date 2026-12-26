# opnsense-libavif-src: provenance

The upstream source files of `graphics/libavif` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/libavif) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `AOMediaCodec-libavif-v1.4.1_GH0.tar.gz` | `d4aea31a4becb3273ba7968221be2e48148ba05eb8a68d14e671963e17785648` | 14,528,943 |
| `kmurray-libargparse-ee74d1b_GH0.tar.gz` | `02348f0c63e7ffd0760ba035f2f55e5d07f10c9b37da8fd61a054eba5314c75d` | 22,393 |

Ports built from these files: `graphics/libavif`.

Packages: libavif 1.4.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
