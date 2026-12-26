# opnsense-py-setuptools-rust-src: provenance

The upstream source files of `devel/py-setuptools-rust` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-setuptools-rust) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `setuptools_rust-1.12.1.tar.gz` | `85ae70989d96c9cfeb5ef79cf3bac2d5200bc5564f720a06edceedbdf6664640` | 310,852 |

Ports built from these files: `devel/py-setuptools-rust`.

Packages: py313-setuptools-rust 1.12.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
