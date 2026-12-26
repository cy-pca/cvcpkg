# opnsense-gtk-doc-src: provenance

The upstream source files of `textproc/gtk-doc` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/gtk-doc) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gnome/gtk-doc-1.36.1.tar.xz` | `0e517a5f97069831181be177516bde8aa8b3922398f2bdb09e265d22aecadbc5` | 594,020 |

Ports built from these files: `textproc/gtk-doc`.

Packages: gtk-doc 1.36.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
