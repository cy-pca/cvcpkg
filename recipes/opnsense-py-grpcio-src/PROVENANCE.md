# opnsense-py-grpcio-src: provenance

The upstream source files of `devel/py-grpcio` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-grpcio) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `grpcio-1.78.1.tar.gz` | `27c625532d33ace45d57e775edf1982e183ff8641c72e4e91ef7ba667a149d72` | 12,835,760 |

Ports built from these files: `devel/py-grpcio`.

Packages: py313-grpcio 1.78.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
