# opnsense-gdbm-src: provenance

The upstream source files of `databases/gdbm` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/gdbm) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gdbm-1.26.tar.gz` | `6a24504a14de4a744103dcb936be976df6fbe88ccff26065e54c1c47946f4a5e` | 1,226,591 |

Ports built from these files: `databases/gdbm`.

Packages: gdbm 1.26. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
