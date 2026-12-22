# opnsense-py-distlib-src: provenance

The upstream source files of `devel/py-distlib` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-distlib) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `distlib-0.4.2.tar.gz` | `baeb401c90f27acd15c4861ae0847d1e731c27ac3dbf4210643ba61fa1e813db` | 614,914 |

Ports built from these files: `devel/py-distlib`.

Packages: py313-distlib 0.4.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
