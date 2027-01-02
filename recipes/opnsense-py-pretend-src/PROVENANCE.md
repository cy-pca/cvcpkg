# opnsense-py-pretend-src: provenance

The upstream source files of `devel/py-pretend` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pretend) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `alex-pretend-v1.0.9_GH0.tar.gz` | `890313320280455daeaa11100e8b765093fee7839ae946de38333601fe544a16` | 5,656 |

Ports built from these files: `devel/py-pretend`.

Packages: py313-pretend 1.0.9_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
