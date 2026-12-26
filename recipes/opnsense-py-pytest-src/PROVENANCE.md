# opnsense-py-pytest-src: provenance

The upstream source files of `devel/py-pytest` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pytest) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pytest-8.4.2.tar.gz` | `86c0d0b93306b961d58d62a4db4879f27fe25513d4b969df351abdddb3c30e01` | 1,519,618 |

Ports built from these files: `devel/py-pytest`.

Packages: py313-pytest 8.4.2_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
