# opnsense-py-pillow-src: provenance

The upstream source files of `graphics/py-pillow` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/py-pillow) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pillow-11.3.0.tar.gz` | `3828ee7586cd0b2091b6209e5ad53e20d0649bbe87164a459d0676e035e8f523` | 47,113,069 |

Ports built from these files: `graphics/py-pillow`.

Packages: py313-pillow 11.3.0_2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
