# opnsense-py-numexpr-src: provenance

The upstream source files of `math/py-numexpr` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/py-numexpr) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `numexpr-2.14.1.tar.gz` | `4be00b1086c7b7a5c32e31558122b7b80243fe098579b170967da83f3152b48b` | 119,400 |

Ports built from these files: `math/py-numexpr`.

Packages: py313-numexpr 2.14.1_2. In the OPNsense 26.7 nano image: py313-numexpr 2.14.1_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
