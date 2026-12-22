# opnsense-py-python-memcached-src: provenance

The upstream source files of `databases/py-python-memcached` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/py-python-memcached) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `python-memcached-1.62.tar.gz` | `0285470599b7f593fbf3bec084daa1f483221e68c1db2cf1d846a9f7c2655103` | 28,591 |

Ports built from these files: `databases/py-python-memcached`.

Packages: py313-python-memcached 1.62_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
