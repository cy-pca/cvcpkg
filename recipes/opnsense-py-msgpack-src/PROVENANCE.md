# opnsense-py-msgpack-src: provenance

The upstream source files of `devel/py-msgpack` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-msgpack) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `msgpack-1.1.2.tar.gz` | `3b60763c1373dd60f398488069bcdc703cd08a711477b5d480eecc9f9626f47e` | 173,581 |

Ports built from these files: `devel/py-msgpack`.

Packages: py313-msgpack 1.1.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
