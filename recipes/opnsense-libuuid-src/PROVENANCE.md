# opnsense-libuuid-src: provenance

The upstream source files of `misc/libuuid` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/misc/libuuid) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `util-linux-util-linux-v2.42.2_GH0.tar.gz` | `a451596f794739216da2e98398e31958ecf455f2372d99a12194a468e852e834` | 18,103,093 |

Ports built from these files: `misc/libuuid`.

Packages: libuuid 2.42.2. In the OPNsense 26.7 nano image: libuuid 2.42.2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
