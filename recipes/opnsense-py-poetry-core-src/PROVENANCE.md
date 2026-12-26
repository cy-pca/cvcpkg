# opnsense-py-poetry-core-src: provenance

The upstream source files of `devel/py-poetry-core` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-poetry-core) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `poetry_core-2.4.1.tar.gz` | `89dceb6c10e9c6d8650a16183400e3c9ff9ddee13b0a81023b5575334a2b3744` | 413,699 |

Ports built from these files: `devel/py-poetry-core`.

Packages: py313-poetry-core 2.4.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
