# opnsense-samplicator-src: provenance

The upstream source files of `net/samplicator` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/samplicator) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `sleinen-samplicator-1.3.8rc1_GH0.tar.gz` | `4ad81d213d1f5242ca3cdc3e512c347f17dfc519986cb4d1ed2c8ba23f473347` | 29,759 |

Ports built from these files: `net/samplicator`.

Packages: samplicator 1.3.8.r1_1. In the OPNsense 26.7 nano image: samplicator 1.3.8.r1_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
