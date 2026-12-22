# opnsense-texlive-tlmgr-src: provenance

The upstream source files of `print/texlive-tlmgr` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/texlive-tlmgr) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `TeX/texlive-20250308-extra.tar.xz` | `ea69cfecbc9b138acbc45476e8cb4d9357f5e4e45fd12b3bf9ceabbebd7669d2` | 2,036,440 |
| `TeX/texlive-20250308-source.tar.xz` | `fffdb1a3d143c177a4398a2229a40d6a88f18098e5f6dcfd57648c9f2417490f` | 111,136,556 |

Ports built from these files: `print/texlive-tlmgr`.

Packages: texlive-tlmgr 20250308. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
