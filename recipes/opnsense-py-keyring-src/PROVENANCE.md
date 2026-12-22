# opnsense-py-keyring-src: provenance

The upstream source files of `security/py-keyring` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-keyring) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `keyring-25.6.0.tar.gz` | `0b39998aa941431eb3d9b0d4b2460bc773b9df6fed7621c2dfb291a7e0187a66` | 62,750 |

Ports built from these files: `security/py-keyring`.

Packages: py313-keyring 25.6.0,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
