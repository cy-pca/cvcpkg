# opnsense-py-pycairo-src: provenance

The upstream source files of `graphics/py-pycairo` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/py-pycairo) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pycairo-1.29.0.tar.gz` | `f3f7fde97325cae80224c09f12564ef58d0d0f655da0e3b040f5807bd5bd3142` | 665,871 |

Ports built from these files: `graphics/py-pycairo`.

Packages: py313-pycairo 1.29.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
