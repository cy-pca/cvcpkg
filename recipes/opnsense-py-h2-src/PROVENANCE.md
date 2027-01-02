# opnsense-py-h2-src: provenance

The upstream source files of `www/py-h2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-h2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `h2-4.3.0.tar.gz` | `6c59efe4323fa18b47a632221a1888bd7fde6249819beda254aeca909f221bf1` | 2,152,026 |

Ports built from these files: `www/py-h2`.

Packages: py313-h2 4.3.0. In the OPNsense 26.7 nano image: py313-h2 4.3.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
