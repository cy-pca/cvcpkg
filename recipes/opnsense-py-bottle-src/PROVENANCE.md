# opnsense-py-bottle-src: provenance

The upstream source files of `www/py-bottle` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-bottle) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `bottle-0.13.4.tar.gz` | `787e78327e12b227938de02248333d788cfe45987edca735f8f88e03472c3f47` | 98,717 |

Ports built from these files: `www/py-bottle`.

Packages: py313-bottle 0.13.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
