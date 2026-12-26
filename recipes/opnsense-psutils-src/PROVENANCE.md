# opnsense-psutils-src: provenance

The upstream source files of `print/psutils` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/psutils) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `psutils-p17.tar.gz` | `3853eb79584ba8fbe27a815425b65a9f7f15b258e0d43a05a856bdb75d588ae4` | 62,039 |

Ports built from these files: `print/psutils`.

Packages: psutils 1.17_6. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
