# opnsense-py-natsort-src: provenance

The upstream source files of `devel/py-natsort` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-natsort) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `natsort-8.4.0.tar.gz` | `45312c4a0e5507593da193dedd04abb1469253b601ecaf63445ad80f0a1ea581` | 76,575 |

Ports built from these files: `devel/py-natsort`.

Packages: py313-natsort 8.4.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
