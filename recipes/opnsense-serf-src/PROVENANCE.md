# opnsense-serf-src: provenance

The upstream source files of `www/serf` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/serf) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `serf-1.3.10.tar.bz2` | `be81ef08baa2516ecda76a77adf7def7bc3227eeb578b9a33b45f7b41dc064e6` | 147,744 |

Ports built from these files: `www/serf`.

Packages: serf 1.3.10_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
