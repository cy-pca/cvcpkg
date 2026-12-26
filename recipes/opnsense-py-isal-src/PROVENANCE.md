# opnsense-py-isal-src: provenance

The upstream source files of `devel/py-isal` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-isal) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `isal-1.8.0.tar.gz` | `124233e9a31a62030a07aafd48c26689561926f4e10417ed3ea46c211218f2b4` | 4,133,365 |

Ports built from these files: `devel/py-isal`.

Packages: py313-isal 1.8.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
