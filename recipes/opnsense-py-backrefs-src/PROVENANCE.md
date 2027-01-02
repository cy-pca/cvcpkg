# opnsense-py-backrefs-src: provenance

The upstream source files of `textproc/py-backrefs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-backrefs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `backrefs-7.0.tar.gz` | `4989bb9e1e99eb23647c7160ed51fb21d0b41b5d200f2d3017da41e023097e82` | 7,012,453 |

Ports built from these files: `textproc/py-backrefs`.

Packages: py313-backrefs 7.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
