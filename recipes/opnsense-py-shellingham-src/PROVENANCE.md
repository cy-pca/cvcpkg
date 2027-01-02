# opnsense-py-shellingham-src: provenance

The upstream source files of `devel/py-shellingham` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-shellingham) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `shellingham-1.5.4.tar.gz` | `8dbca0739d487e5bd35ab3ca4b36e11c4078f3a234bfce294b0a0291363404de` | 10,310 |

Ports built from these files: `devel/py-shellingham`.

Packages: py313-shellingham 1.5.4_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
