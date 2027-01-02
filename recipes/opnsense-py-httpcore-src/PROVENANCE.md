# opnsense-py-httpcore-src: provenance

The upstream source files of `www/py-httpcore` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-httpcore) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `httpcore-1.0.9.tar.gz` | `6e34463af53fd2ab5d807f399a9b45ea31c3dfa2276f15a2c3f00afff6e176e8` | 85,484 |

Ports built from these files: `www/py-httpcore`.

Packages: py313-httpcore 1.0.9. In the OPNsense 26.7 nano image: py313-httpcore 1.0.9.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
