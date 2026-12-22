# opnsense-py-cffi-src: provenance

The upstream source files of `devel/py-cffi` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-cffi) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cffi-2.0.0.tar.gz` | `44d1b5909021139fe36001ae048dbdde8214afa20200eda0f64c068cac5d5529` | 523,588 |

Ports built from these files: `devel/py-cffi`.

Packages: py313-cffi 2.0.0. In the OPNsense 26.7 nano image: py313-cffi 2.0.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
