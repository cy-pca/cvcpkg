# opnsense-py-cryptography-vectors-src: provenance

The upstream source files of `security/py-cryptography-vectors` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-cryptography-vectors) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cryptography_vectors-48.0.0.tar.gz` | `69836f597ddfbe3920b3c90d1f18e5560973f0791b90e1921ad345e8111ac23e` | 54,877,461 |

Ports built from these files: `security/py-cryptography-vectors`.

Packages: py313-cryptography-vectors 48.0.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
