# opnsense-py-multidict-src: provenance

The upstream source files of `www/py-multidict` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-multidict) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `multidict-6.7.1.tar.gz` | `ec6652a1bee61c53a3e5776b6049172c53b6aaba34f18c9ad04f82712bac623d` | 102,010 |

Ports built from these files: `www/py-multidict`.

Packages: py313-multidict 6.7.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
