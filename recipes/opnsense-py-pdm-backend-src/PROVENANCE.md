# opnsense-py-pdm-backend-src: provenance

The upstream source files of `devel/py-pdm-backend` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pdm-backend) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pdm_backend-2.4.8.tar.gz` | `d8ef85d2c4306ee67195412d701fae9983e84ec6574598e26798ae26b7b3c7e0` | 119,572 |

Ports built from these files: `devel/py-pdm-backend`.

Packages: py313-pdm-backend 2.4.8. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
