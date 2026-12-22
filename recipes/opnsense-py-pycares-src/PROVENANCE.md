# opnsense-py-pycares-src: provenance

The upstream source files of `dns/py-pycares` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/py-pycares) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pycares-5.0.1.tar.gz` | `5a3c249c830432631439815f9a818463416f2a8cbdb1e988e78757de9ae75081` | 652,222 |

Ports built from these files: `dns/py-pycares`.

Packages: py313-pycares 5.0.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
