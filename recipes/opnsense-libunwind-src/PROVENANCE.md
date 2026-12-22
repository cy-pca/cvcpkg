# opnsense-libunwind-src: provenance

The upstream source files of `devel/libunwind` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libunwind) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `2ad7f439d6d04a808947e04b07e1efb34371c8b2.patch` | `87fdd01ce33faa27f001895e0c672c172dfd8b14e5dec69f0466ac7ecabd85e6` | 1,201 |
| `b841b2a2665da25dd28fd16977a77bf8b3494dc7.patch` | `56570397cbdd40ef36d3fe06538357651b2a7923780bc7e49b486857eb4999b5` | 953 |
| `libunwind-1.8.3.tar.gz` | `be30d910e67f58d82e753231f1357f326a1a088acf126b21ff77e60aab19b90b` | 981,017 |

Ports built from these files: `devel/libunwind`.

Packages: libunwind 20250904. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
