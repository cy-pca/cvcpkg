# opnsense-py-aiodns-src: provenance

The upstream source files of `dns/py-aiodns` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/py-aiodns) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `aiodns-4.0.0.tar.gz` | `17be26a936ba788c849ba5fd20e0ba69d8c46e6273e846eb5430eae2630ce5b1` | 26,204 |

Ports built from these files: `dns/py-aiodns`.

Packages: py313-aiodns 4.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
