# opnsense-pylint-src: provenance

The upstream source files of `devel/pylint` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/pylint) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pylint-4.0.5.tar.gz` | `8cd6a618df75deb013bd7eb98327a95f02a6fb839205a6bbf5456ef96afb317c` | 1,572,474 |

Ports built from these files: `devel/pylint`.

Packages: pylint-py313 4.0.5_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
