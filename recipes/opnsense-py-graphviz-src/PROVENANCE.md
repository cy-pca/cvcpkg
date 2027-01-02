# opnsense-py-graphviz-src: provenance

The upstream source files of `graphics/py-graphviz` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/py-graphviz) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `graphviz-0.10.1.zip` | `d311be4fddfe832a56986ac5e1d6e8715d7fcb0208560da79d1bb0f72abef41f` | 167,590 |

Ports built from these files: `graphics/py-graphviz`.

Packages: py313-graphviz 0.10.1_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
