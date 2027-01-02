# opnsense-py-dunamai-src: provenance

The upstream source files of `devel/py-dunamai` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-dunamai) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dunamai-1.26.1.tar.gz` | `3b46007bd65b00b4824ead0a1aee365fd22d0ec2b9c219497d4fd48f52860c8b` | 45,567 |

Ports built from these files: `devel/py-dunamai`.

Packages: py313-dunamai 1.26.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
