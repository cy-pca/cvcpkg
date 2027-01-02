# opnsense-py-ujson-src: provenance

The upstream source files of `devel/py-ujson` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-ujson) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ujson-5.12.1.tar.gz` | `5b7e96406c301a1366534479a7352ec40ec68bb327c0c119091635acd5925e35` | 7,164,538 |

Ports built from these files: `devel/py-ujson`.

Packages: py313-ujson 5.12.1. In the OPNsense 26.7 nano image: py313-ujson 5.12.1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
