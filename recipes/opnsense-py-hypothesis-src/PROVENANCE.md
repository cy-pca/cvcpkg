# opnsense-py-hypothesis-src: provenance

The upstream source files of `devel/py-hypothesis` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-hypothesis) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hypothesis-6.152.9.tar.gz` | `de4711d69ce3a18009047c3b44882810fd0c0348c1558e920a4b0d2c45f59e1e` | 472,009 |

Ports built from these files: `devel/py-hypothesis`.

Packages: py313-hypothesis 6.152.9. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
