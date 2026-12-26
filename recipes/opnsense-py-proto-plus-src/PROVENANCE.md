# opnsense-py-proto-plus-src: provenance

The upstream source files of `devel/py-proto-plus` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-proto-plus) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `proto_plus-1.28.0.tar.gz` | `38e5696342835b08fc116f30a25665b29531cda9d5d5643e9b81fc312385abd9` | 57,221 |

Ports built from these files: `devel/py-proto-plus`.

Packages: py313-proto-plus 1.28.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
