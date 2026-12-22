# opnsense-png-src: provenance

The upstream source files of `graphics/png` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/png) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libpng-1.6.58-apng.patch.gz` | `eee7dea22ed502868017971c86c63c4ed1e6085de0baebfdcc3d3322f00f3eb0` | 10,671 |
| `libpng-1.6.58.tar.xz` | `28eb403f51f0f7405249132cecfe82ea5c0ef97f1b32c5a65828814ae0d34775` | 1,070,096 |

Ports built from these files: `graphics/png`.

Packages: png 1.6.58. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
