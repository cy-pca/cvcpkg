# opnsense-py-pbr-src: provenance

The upstream source files of `devel/py-pbr` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pbr) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pbr-7.0.3.tar.gz` | `b46004ec30a5324672683ec848aed9e8fc500b0d261d40a3229c2d2bbfcedc29` | 135,625 |

Ports built from these files: `devel/py-pbr`.

Packages: py313-pbr 7.0.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
