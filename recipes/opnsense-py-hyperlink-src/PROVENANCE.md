# opnsense-py-hyperlink-src: provenance

The upstream source files of `www/py-hyperlink` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-hyperlink) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hyperlink-21.0.0.tar.gz` | `427af957daa58bc909471c6c40f74c5450fa123dd093fc53efd2e91d2705a56b` | 140,743 |

Ports built from these files: `www/py-hyperlink`.

Packages: py313-hyperlink 21.0.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
