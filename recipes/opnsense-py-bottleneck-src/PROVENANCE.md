# opnsense-py-bottleneck-src: provenance

The upstream source files of `math/py-bottleneck` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/py-bottleneck) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `bottleneck-1.6.0.tar.gz` | `028d46ee4b025ad9ab4d79924113816f825f62b17b87c9e1d0d8ce144a4a0e31` | 104,311 |

Ports built from these files: `math/py-bottleneck`.

Packages: py313-bottleneck 1.6.0_2. In the OPNsense 26.7 nano image: py313-bottleneck 1.6.0_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
