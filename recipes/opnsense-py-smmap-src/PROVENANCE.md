# opnsense-py-smmap-src: provenance

The upstream source files of `devel/py-smmap` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-smmap) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `smmap-5.0.3.tar.gz` | `4d9debb8b99007ae47165abc08670bd74cb74b5227dda7f643eccc4e9eb5642c` | 22,506 |

Ports built from these files: `devel/py-smmap`.

Packages: py313-smmap 5.0.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
