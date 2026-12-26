# opnsense-py-quart-trio-src: provenance

The upstream source files of `www/py-quart-trio` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-quart-trio) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `quart_trio-0.12.0.tar.gz` | `02ec840998d0e897eeabc0e5f48c12d8204e91a823870fd0b8b2f7331b44198c` | 14,979 |

Ports built from these files: `www/py-quart-trio`.

Packages: py313-quart-trio 0.12.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
