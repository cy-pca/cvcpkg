# opnsense-py-packaging-src: provenance

The upstream source files of `devel/py-packaging` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-packaging) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `packaging-26.2.tar.gz` | `ff452ff5a3e828ce110190feff1178bb1f2ea2281fa2075aadb987c2fb221661` | 228,134 |

Ports built from these files: `devel/py-packaging`.

Packages: py313-packaging 26.2. In the OPNsense 26.7 nano image: py313-packaging 26.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
