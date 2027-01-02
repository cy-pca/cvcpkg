# opnsense-libffi-src: provenance

The upstream source files of `devel/libffi` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libffi) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libffi-3.6.0.tar.gz` | `31ff1fe32deaebfbb388727f32677bb254bf2a41382c51464c0b1837c9ee9828` | 1,475,449 |

Ports built from these files: `devel/libffi`.

Packages: libffi 3.6.0. In the OPNsense 26.7 nano image: libffi 3.6.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
