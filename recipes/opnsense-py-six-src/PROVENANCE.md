# opnsense-py-six-src: provenance

The upstream source files of `devel/py-six` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-six) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `six-1.17.0.tar.gz` | `ff70335d468e7eb6ec65b95b99d3a2836546063f63acc5171de367e834932a81` | 34,031 |

Ports built from these files: `devel/py-six`.

Packages: py313-six 1.17.0. In the OPNsense 26.7 nano image: py313-six 1.17.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
