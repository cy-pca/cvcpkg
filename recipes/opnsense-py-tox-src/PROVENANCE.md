# opnsense-py-tox-src: provenance

The upstream source files of `devel/py-tox` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-tox) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `tox-4.36.0.tar.gz` | `dfd56fd563d79b866fa4800a9ea75ec40b80fb14c6238e38e4949537b859aa0e` | 210,043 |

Ports built from these files: `devel/py-tox`.

Packages: py313-tox 4.36.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
