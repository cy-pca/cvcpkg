# opnsense-cairo-src: provenance

The upstream source files of `graphics/cairo` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/graphics/cairo) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `cairo-1.18.2.tar.xz` | `a62b9bb42425e844cc3d6ddde043ff39dbabedd1542eba57a2eb79f85889d45a` | 32,574,256 |
| `f19e2fe080ddcfce93c8234a919fd882f3d63362.patch` | `02761fc52de43709850f287b52e39993fda3abe1f1d6de969fdfd05dac1d4e86` | 1,126 |

Ports built from these files: `graphics/cairo`.

Packages: cairo 1.18.2,3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
