# opnsense-py-protobuf-src: provenance

The upstream source files of `devel/py-protobuf` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-protobuf) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `protobuf-6.33.6.tar.gz` | `a6768d25248312c297558af96a9f9c929e8c4cee0659cb07e780731095f38135` | 444,531 |

Ports built from these files: `devel/py-protobuf`.

Packages: py313-protobuf 6.33.6,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
