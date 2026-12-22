# opnsense-pftop-src: provenance

The upstream source files of `sysutils/pftop` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/pftop) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pftop-0.13.tar.gz` | `fa5a12553813344345040968a8b7dcd24b53f5a36145e03a6c24aae9445c6d0d` | 62,669 |

Ports built from these files: `sysutils/pftop`.

Packages: pftop 0.13. In the OPNsense 26.7 nano image: pftop 0.13.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
