# opnsense-iftop-src: provenance

The upstream source files of `net-mgmt/iftop` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net-mgmt/iftop) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `iftop-1.0pre4.tar.gz` | `f733eeea371a7577f8fe353d86dd88d16f5b2a2e702bd96f5ffb2c197d9b4f97` | 204,665 |

Ports built from these files: `net-mgmt/iftop`.

Packages: iftop 1.0.p4_1. In the OPNsense 26.7 nano image: iftop 1.0.p4_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
