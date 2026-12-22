# opnsense-py-time-machine-src: provenance

The upstream source files of `devel/py-time-machine` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-time-machine) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `time_machine-2.13.0.tar.gz` | `c23b2408e3adcedec84ea1131e238f0124a5bc0e491f60d1137ad7239b37c01a` | 24,606 |

Ports built from these files: `devel/py-time-machine`.

Packages: py313-time-machine 2.13.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
