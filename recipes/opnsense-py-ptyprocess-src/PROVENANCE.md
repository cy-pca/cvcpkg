# opnsense-py-ptyprocess-src: provenance

The upstream source files of `sysutils/py-ptyprocess` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/py-ptyprocess) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ptyprocess-0.7.0.tar.gz` | `5c5d0a3b48ceee0b48485e0c26037c0acd7d29765ca3fbb5cb3831d347423220` | 70,762 |

Ports built from these files: `sysutils/py-ptyprocess`.

Packages: py313-ptyprocess 0.7.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
