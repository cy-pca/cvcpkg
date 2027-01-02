# opnsense-py-anyio-src: provenance

The upstream source files of `devel/py-anyio` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-anyio) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `anyio-4.13.0.tar.gz` | `334b70e641fd2221c1505b3890c69882fe4a2df910cba14d97019b90b24439dc` | 231,622 |

Ports built from these files: `devel/py-anyio`.

Packages: py313-anyio 4.13.0. In the OPNsense 26.7 nano image: py313-anyio 4.13.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
