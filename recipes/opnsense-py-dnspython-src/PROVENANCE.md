# opnsense-py-dnspython-src: provenance

The upstream source files of `dns/py-dnspython` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/py-dnspython) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dnspython-2.8.0.tar.gz` | `181d3c6996452cb1189c4046c61599b84a5a86e099562ffde77d26984ff26d0f` | 368,251 |

Ports built from these files: `dns/py-dnspython`.

Packages: py313-dnspython 2.8.0_1,1. In the OPNsense 26.7 nano image: py313-dnspython 2.8.0_1,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
