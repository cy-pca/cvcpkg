# opnsense-py-lxml-src: provenance

The upstream source files of `devel/py-lxml` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-lxml) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lxml-6.1.1.tar.gz` | `ba96ae44888e0185281e937633a743ea90d5a196c6000f82565ebb0580012d40` | 4,197,430 |

Ports built from these files: `devel/py-lxml`.

Packages: py313-lxml 6.1.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
