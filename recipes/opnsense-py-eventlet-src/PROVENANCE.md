# opnsense-py-eventlet-src: provenance

The upstream source files of `net/py-eventlet` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/py-eventlet) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `eventlet-0.41.0.tar.gz` | `35df85f0ccd3e73effb6fd9f1ceae46b500b966c7da1817289c323a307bd397b` | 565,911 |

Ports built from these files: `net/py-eventlet`.

Packages: py313-eventlet 0.41.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
