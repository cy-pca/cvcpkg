# opnsense-py-semantic-version-src: provenance

The upstream source files of `devel/py-semantic-version` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-semantic-version) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `semantic_version-2.10.0.tar.gz` | `bdabb6d336998cbb378d4b9db3a4b56a1e3235701dc05ea2690d9a997ed5041c` | 52,289 |

Ports built from these files: `devel/py-semantic-version`.

Packages: py313-semantic-version 2.10.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
