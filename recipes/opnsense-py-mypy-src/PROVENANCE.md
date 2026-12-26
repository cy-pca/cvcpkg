# opnsense-py-mypy-src: provenance

The upstream source files of `devel/py-mypy` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-mypy) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mypy-2.1.0.tar.gz` | `81e76ad12c2d804512e9b13240d1588316531bfba07558286078bfbce9613633` | 3,898,359 |

Ports built from these files: `devel/py-mypy`.

Packages: py313-mypy 2.1.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
