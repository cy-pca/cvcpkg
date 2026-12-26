# opnsense-py-pkgconfig-src: provenance

The upstream source files of `devel/py-pkgconfig` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pkgconfig) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pkgconfig-1.6.0.tar.gz` | `4a5a6631ce937fafac457104a40d558785a658bbdca5c49b6295bc3fd651907f` | 5,691 |

Ports built from these files: `devel/py-pkgconfig`.

Packages: py313-pkgconfig 1.6.0,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
