# opnsense-py-redis-src: provenance

The upstream source files of `databases/py-redis` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/py-redis) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `redis-7.4.0.tar.gz` | `64a6ea7bf567ad43c964d2c30d82853f8df927c5c9017766c55a1d1ed95d18ad` | 4,943,913 |

Ports built from these files: `databases/py-redis`.

Packages: py313-redis 7.4.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
