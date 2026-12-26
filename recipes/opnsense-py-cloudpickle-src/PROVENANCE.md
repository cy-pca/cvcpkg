# opnsense-py-cloudpickle-src: provenance

The upstream source files of `devel/py-cloudpickle` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-cloudpickle) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cloudpickle-3.1.2.tar.gz` | `7fda9eb655c9c230dab534f1983763de5835249750e85fbcef43aaa30a9a2414` | 22,330 |

Ports built from these files: `devel/py-cloudpickle`.

Packages: py313-cloudpickle 3.1.2_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
