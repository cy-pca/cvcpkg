# opnsense-py-fonttools-src: provenance

The upstream source files of `print/py-fonttools` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/py-fonttools) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `fonttools-4.63.0.tar.gz` | `caeb583deeb5168e694b65cda8b4ee62abedfa66cf88488734466f2366b9c4e0` | 3,597,189 |

Ports built from these files: `print/py-fonttools`.

Packages: py313-fonttools 4.63.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
