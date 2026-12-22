# opnsense-pam-src: provenance

The upstream source files of `opnsense/pam` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/pam) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `opnsense-pam_opnsense-24.1_GH0.tar.gz` | `d3226e5ebace046362c6eb81ecdbd22b62c8cdbcef54695e7eb5bcce0591470f` | 4,600 |

Ports built from these files: `opnsense/pam`.

Packages: pam_opnsense 24.1. In the OPNsense 26.7 nano image: pam_opnsense 24.1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
