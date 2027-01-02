# opnsense-vim-src: provenance

The upstream source files of `editors/vim` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/editors/vim) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `vim-vim-v9.2.0738_GH0.tar.gz` | `9c800239477c3bc072b236d86f7deb3714ac29e59b6fbb618b45b0df953fe221` | 19,863,637 |

Ports built from these files: `sysutils/xxd`.

Packages: xxd 9.2.0738. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
