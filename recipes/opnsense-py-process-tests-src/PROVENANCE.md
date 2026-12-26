# opnsense-py-process-tests-src: provenance

The upstream source files of `devel/py-process-tests` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-process-tests) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `process-tests-3.0.0.tar.gz` | `e5d57dea7161251e91cadb84bf3ecc85275fb121fd478e579f800777b1d424bd` | 15,165 |

Ports built from these files: `devel/py-process-tests`.

Packages: py313-process-tests 3.0.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
