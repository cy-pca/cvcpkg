# opnsense-py-hpack-src: provenance

The upstream source files of `www/py-hpack` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-hpack) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hpack-4.1.0.tar.gz` | `ec5eca154f7056aa06f196a557655c5b009b382873ac8d1e66e79e87535f1dca` | 51,276 |

Ports built from these files: `www/py-hpack`.

Packages: py313-hpack 4.1.0. In the OPNsense 26.7 nano image: py313-hpack 4.1.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
