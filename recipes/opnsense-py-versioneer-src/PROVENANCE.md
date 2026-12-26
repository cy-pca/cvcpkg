# opnsense-py-versioneer-src: provenance

The upstream source files of `devel/py-versioneer` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-versioneer) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `versioneer-0.29.tar.gz` | `5ab283b9857211d61b53318b7c792cf68e798e765ee17c27ade9f6c924235731` | 75,141 |

Ports built from these files: `devel/py-versioneer`.

Packages: py313-versioneer 0.29. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
