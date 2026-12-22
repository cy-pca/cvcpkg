# opnsense-tiff-src: provenance

The upstream source files of `graphics/tiff` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/tiff) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `tiff-4.7.1.tar.xz` | `b92017489bdc1db3a4c97191aa4b75366673cb746de0dce5d7a749d5954681ba` | 2,358,600 |

Ports built from these files: `graphics/tiff`.

Packages: tiff 4.7.1_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
