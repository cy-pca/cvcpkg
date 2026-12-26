# opnsense-py-fastjsonschema-src: provenance

The upstream source files of `devel/py-fastjsonschema` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-fastjsonschema) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `fastjsonschema-2.21.2.tar.gz` | `b1eb43748041c880796cd077f1a07c3d94e93ae84bba5ed36800a33554ae05de` | 374,130 |

Ports built from these files: `devel/py-fastjsonschema`.

Packages: py313-fastjsonschema 2.21.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
