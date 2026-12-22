# opnsense-py-gitdb-src: provenance

The upstream source files of `devel/py-gitdb` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-gitdb) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gitdb-4.0.12.tar.gz` | `5ef71f855d191a3326fcfbc0d5da835f26b13fbcba60c32c21091c349ffdb571` | 394,684 |

Ports built from these files: `devel/py-gitdb`.

Packages: py313-gitdb 4.0.12. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
