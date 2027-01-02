# opnsense-oniguruma-src: provenance

The upstream source files of `devel/oniguruma` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/oniguruma) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `onig-6.9.10.tar.gz` | `2a5cfc5ae259e4e97f86b68dfffc152cdaffe94e2060b770cb827238d769fc05` | 979,159 |

Ports built from these files: `devel/oniguruma`.

Packages: oniguruma 6.9.10. In the OPNsense 26.7 nano image: oniguruma 6.9.10.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
