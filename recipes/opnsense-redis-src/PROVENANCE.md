# opnsense-redis-src: provenance

The upstream source files of `databases/redis` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/redis) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `redis-8.8.0.tar.gz` | `88422181efb0c9c0abba332e3e391d409e1e13714b838931669235e5796f704b` | 4,480,031 |

Ports built from these files: `databases/redis`.

Packages: redis 8.8.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
