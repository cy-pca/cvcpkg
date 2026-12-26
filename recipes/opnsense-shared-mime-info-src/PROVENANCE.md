# opnsense-shared-mime-info-src: provenance

The upstream source files of `misc/shared-mime-info` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/misc/shared-mime-info) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `shared-mime-info-2.4.tar.bz2` | `32dc32ae39ff1c1bf8434dd3b36770b48538a1772bc0298509d034f057005992` | 7,096,347 |
| `xdg-xdgmime-e861d3eb3d522a9c22c5a870526728e2a3d9fc04_GL0.tar.gz` | `b896fe190c3c43b5bf0b74473b4dc1eb7c5c210d2e33a073168d7a7ffe4137ad` | 38,138 |

Ports built from these files: `misc/shared-mime-info`.

Packages: shared-mime-info 2.4_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
