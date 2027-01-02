# opnsense-py-flit-src: provenance

The upstream source files of `devel/py-flit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-flit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `flit-3.12.0.tar.gz` | `1c80f34dd96992e7758b40423d2809f48f640ca285d0b7821825e50745ec3740` | 155,038 |

Ports built from these files: `devel/py-flit`.

Packages: py313-flit 3.12.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
