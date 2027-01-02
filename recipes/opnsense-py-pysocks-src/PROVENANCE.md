# opnsense-py-pysocks-src: provenance

The upstream source files of `net/py-pysocks` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/py-pysocks) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PySocks-1.7.1.tar.gz` | `3f8804571ebe159c380ac6de37643bb4685970655d3bba243530d6558b799aa0` | 284,429 |

Ports built from these files: `net/py-pysocks`.

Packages: py313-pysocks 1.7.1_1. In the OPNsense 26.7 nano image: py313-pysocks 1.7.1_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
