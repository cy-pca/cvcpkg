# opnsense-py-jeepney-src: provenance

The upstream source files of `devel/py-jeepney` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-jeepney) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `jeepney-0.9.0.tar.gz` | `cf0e9e845622b81e4a28df94c40345400256ec608d0e55bb8a3feaa9163f5732` | 106,758 |

Ports built from these files: `devel/py-jeepney`.

Packages: py313-jeepney 0.9.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
