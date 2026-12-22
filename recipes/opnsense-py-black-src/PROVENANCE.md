# opnsense-py-black-src: provenance

The upstream source files of `devel/py-black` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-black) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `black-26.5.1.tar.gz` | `dd321f668053961824bcc1be1cc1df748b2d7e4fa28086b08331e577b0100a73` | 679,439 |

Ports built from these files: `devel/py-black`.

Packages: py313-black 26.5.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
