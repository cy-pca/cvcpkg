# opnsense-py-mongoengine-src: provenance

The upstream source files of `databases/py-mongoengine` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/py-mongoengine) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mongoengine-0.29.3.tar.gz` | `4267702aea433012845cb12b6334bff86a0a3084b5d141c1e4553ea20374a9b4` | 188,213 |

Ports built from these files: `databases/py-mongoengine`.

Packages: py313-mongoengine 0.29.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
