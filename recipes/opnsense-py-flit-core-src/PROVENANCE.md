# opnsense-py-flit-core-src: provenance

The upstream source files of `devel/py-flit-core` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-flit-core) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `flit_core-3.12.0.tar.gz` | `18f63100d6f94385c6ed57a72073443e1a71a4acb4339491615d0f16d6ff01b2` | 53,690 |

Ports built from these files: `devel/py-flit-core`.

Packages: py313-flit-core 3.12.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
