# opnsense-libuv-src: provenance

The upstream source files of `devel/libuv` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libuv) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libuv-v1.52.1-dist.tar.gz` | `c5f14915e2fa7b83b6111c3bc477920559499e10d95f852707420c8725b82d6a` | 1,701,894 |

Ports built from these files: `devel/libuv`.

Packages: libuv 1.52.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
