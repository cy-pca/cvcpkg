# opnsense-py-wcwidth-src: provenance

The upstream source files of `devel/py-wcwidth` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-wcwidth) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `wcwidth-0.7.0.tar.gz` | `90e3a7ea092341c44b99562e75d09e4d5160fe7a3974c6fb842a101a95e7eed0` | 182,132 |

Ports built from these files: `devel/py-wcwidth`.

Packages: py313-wcwidth 0.7.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
