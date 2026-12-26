# opnsense-py-types-psutil-src: provenance

The upstream source files of `devel/py-types-psutil` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-types-psutil) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `types_psutil-7.2.2.20260518.tar.gz` | `9f825f631463a5b4d26f19f63aebc9ec25f01140d655026f3ad8a67841f9b331` | 26,660 |

Ports built from these files: `devel/py-types-psutil`.

Packages: py313-types-psutil 7.2.2.20260518. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
