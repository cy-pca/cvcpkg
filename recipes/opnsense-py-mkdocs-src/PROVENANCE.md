# opnsense-py-mkdocs-src: provenance

The upstream source files of `textproc/py-mkdocs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocs-1.6.1.tar.gz` | `7b432f01d928c084353ab39c57282f29f92136665bdd6abf7c1ec8d822ef86f2` | 3,889,159 |

Ports built from these files: `textproc/py-mkdocs`.

Packages: py313-mkdocs 1.6.1_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
