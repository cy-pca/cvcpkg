# opnsense-sqlite3-src: provenance

The upstream source files of `databases/sqlite3` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/sqlite3) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `sqlite-src-3530300.zip` | `bb80bf8a3bffc19241ce8aba5a4bc74e9c3980013cb0b5f0f0976a99516942af` | 14,537,772 |

Ports built from these files: `databases/sqlite3`.

Packages: sqlite3 3.53.3,1. In the OPNsense 26.7 nano image: sqlite3 3.53.3,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
