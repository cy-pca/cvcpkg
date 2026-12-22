# opnsense-py-coveralls-src: provenance

The upstream source files of `devel/py-coveralls` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-coveralls) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `coveralls-4.1.0.tar.gz` | `dab364025ba80cbb95ce56c6fc62cd9172d7fd637060ea235dde99d9b46a4494` | 12,736 |

Ports built from these files: `devel/py-coveralls`.

Packages: py313-coveralls 4.1.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
