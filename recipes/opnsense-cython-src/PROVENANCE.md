# opnsense-cython-src: provenance

The upstream source files of `lang/cython` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/cython) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cython-3.2.4.tar.gz` | `84226ecd313b233da27dc2eb3601b4f222b8209c3a7216d8733b031da1dc64e6` | 3,280,291 |

Ports built from these files: `lang/cython`.

Packages: py313-cython 3.2.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
