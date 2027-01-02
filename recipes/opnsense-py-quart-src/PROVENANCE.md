# opnsense-py-quart-src: provenance

The upstream source files of `www/py-quart` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-quart) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `quart-0.20.0.tar.gz` | `08793c206ff832483586f5ae47018c7e40bdd75d886fee3fabbdaa70c2cf505d` | 63,874 |

Ports built from these files: `www/py-quart`.

Packages: py313-quart 0.20.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
