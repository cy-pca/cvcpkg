# opnsense-py-apispec-src: provenance

The upstream source files of `devel/py-apispec` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-apispec) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `apispec-6.10.0.tar.gz` | `0a888555cd4aa5fb7176041be15684154fd8961055e1672e703abf737e8761bf` | 80,631 |

Ports built from these files: `devel/py-apispec`.

Packages: py313-apispec 6.10.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
