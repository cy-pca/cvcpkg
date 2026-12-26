# opnsense-py-sphinx-src: provenance

The upstream source files of `textproc/py-sphinx` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-sphinx) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `python/Sphinx-5.3.0.tar.gz` | `51026de0a9ff9fc13c05d74913ad66047e104f56a129ff73e174eb5c3ee794b5` | 6,811,365 |

Ports built from these files: `textproc/py-sphinx`.

Packages: py313-sphinx 5.3.0_3,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
