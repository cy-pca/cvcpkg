# opnsense-git-src: provenance

The upstream source files of `devel/git` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/git) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `git-2.54.0.tar.xz` | `f689162364c10de79ef89aa8dbf48731eb057e34edbbd20aca510ce0154681a3` | 8,126,372 |
| `git-manpages-2.54.0.tar.xz` | `292062d18f3a215213ea8317ed22b94f02ad9572520b9293164d7db3eb888953` | 622,912 |

Ports built from these files: `devel/git`.

Packages: git 2.54.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
