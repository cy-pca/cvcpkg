# opnsense-py-trio-src: provenance

The upstream source files of `net/py-trio` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/py-trio) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `trio-0.33.0.tar.gz` | `a29b92b73f09d4b48ed249acd91073281a7f1063f09caba5dc70465b5c7aa970` | 605,109 |

Ports built from these files: `net/py-trio`.

Packages: py313-trio 0.33.0. In the OPNsense 26.7 nano image: py313-trio 0.33.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
