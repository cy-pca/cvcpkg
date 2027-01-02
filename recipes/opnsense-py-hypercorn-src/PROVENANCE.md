# opnsense-py-hypercorn-src: provenance

The upstream source files of `www/py-hypercorn` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-hypercorn) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hypercorn-0.18.0.tar.gz` | `d63267548939c46b0247dc8e5b45a9947590e35e64ee73a23c074aa3cf88e9da` | 68,420 |

Ports built from these files: `www/py-hypercorn`.

Packages: py313-hypercorn 0.18.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
