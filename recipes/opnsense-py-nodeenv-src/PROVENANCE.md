# opnsense-py-nodeenv-src: provenance

The upstream source files of `devel/py-nodeenv` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-nodeenv) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `nodeenv-1.10.0.tar.gz` | `996c191ad80897d076bdfba80a41994c2b47c68e224c542b48feba42ba00f8bb` | 55,611 |

Ports built from these files: `devel/py-nodeenv`.

Packages: py313-nodeenv 1.10.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
