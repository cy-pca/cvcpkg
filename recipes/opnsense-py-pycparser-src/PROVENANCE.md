# opnsense-py-pycparser-src: provenance

The upstream source files of `devel/py-pycparser` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pycparser) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pycparser-2.23.tar.gz` | `78816d4f24add8f10a06d6f05b4d424ad9e96cfebf68a4ddc99c65c0720d00c2` | 173,734 |

Ports built from these files: `devel/py-pycparser`.

Packages: py313-pycparser 2.23. In the OPNsense 26.7 nano image: py313-pycparser 2.23.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
