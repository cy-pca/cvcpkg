# opnsense-py-mock-src: provenance

The upstream source files of `devel/py-mock` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-mock) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `testing-cabal-mock-5.2.0_GH0.tar.gz` | `ab700375e77a5213e8def1f61c2d83ca1b50ff9b56b541992dc54784c1274c52` | 90,933 |

Ports built from these files: `devel/py-mock`.

Packages: py313-mock 5.2.0_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
