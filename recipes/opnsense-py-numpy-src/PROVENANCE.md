# opnsense-py-numpy-src: provenance

The upstream source files of `math/py-numpy` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/math/py-numpy) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `numpy-2.4/numpy-2.4.6.tar.gz` | `f3a3570c4a2a16746ac2c31a7c7c7b0c186b95ce902e33db6f28094ed7387dda` | 20,735,807 |
| `numpy-2.4/numpy-html.zip` | `905f823345774ce868c33cb2ccfc0ef4ca3717df0ec45eb8c18429c8763eadb0` | 34,959,264 |

Ports built from these files: `math/py-numpy`.

Packages: py313-numpy 2.4.6_1,1. In the OPNsense 26.7 nano image: py313-numpy 2.4.6_1,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
