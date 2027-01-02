# opnsense-lsof-src: provenance

The upstream source files of `sysutils/lsof` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/lsof) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lsof-org-lsof-4.99.5_GH0.tar.gz` | `3c591556c665196e0aada5982ff43c75e248187bad78bb1368d8fb9c1c527e6e` | 1,135,415 |

Ports built from these files: `sysutils/lsof`.

Packages: lsof 4.99.5,8. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
