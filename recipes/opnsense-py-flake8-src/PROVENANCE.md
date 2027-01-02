# opnsense-py-flake8-src: provenance

The upstream source files of `devel/py-flake8` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-flake8) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `PyCQA-flake8-7.3.0_GH0.tar.gz` | `71a7d2ec4166f83c6fc66e6465a45c49b4565ee29b69f27b335366ce101d8c2b` | 139,555 |

Ports built from these files: `devel/py-flake8`.

Packages: py313-flake8 7.3.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
