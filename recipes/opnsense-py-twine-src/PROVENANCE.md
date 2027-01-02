# opnsense-py-twine-src: provenance

The upstream source files of `devel/py-twine` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-twine) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `twine-6.2.0.tar.gz` | `e5ed0d2fd70c9959770dce51c8f39c8945c574e18173a7b81802dab51b4b75cf` | 172,262 |

Ports built from these files: `devel/py-twine`.

Packages: py313-twine 6.2.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
