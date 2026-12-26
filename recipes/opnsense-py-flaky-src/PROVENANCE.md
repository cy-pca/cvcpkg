# opnsense-py-flaky-src: provenance

The upstream source files of `devel/py-flaky` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-flaky) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `flaky-3.8.1.tar.gz` | `47204a81ec905f3d5acfbd61daeabcada8f9d4031616d9bcb0618461729699f5` | 25,248 |

Ports built from these files: `devel/py-flaky`.

Packages: py313-flaky 3.8.1_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
