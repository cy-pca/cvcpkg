# opnsense-tex-kpathsea-src: provenance

The upstream source files of `devel/tex-kpathsea` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/tex-kpathsea) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `TeX/texlive-20250308-source.tar.xz` | `fffdb1a3d143c177a4398a2229a40d6a88f18098e5f6dcfd57648c9f2417490f` | 111,136,556 |

Ports built from these files: `devel/tex-kpathsea`, `devel/tex-web2c`, `print/tex-basic-engines`, `print/tex-ptexenc`, `print/texlive-base`.

Packages: tex-basic-engines 20250308, tex-kpathsea 6.4.1, tex-ptexenc 1.5.1, tex-web2c 20250308_1, texlive-base 20250308_4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
