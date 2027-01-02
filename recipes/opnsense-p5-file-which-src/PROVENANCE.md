# opnsense-p5-file-which-src: provenance

The upstream source files of `sysutils/p5-File-Which` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/sysutils/p5-File-Which) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `File-Which-1.27.tar.gz` | `3201f1a60e3f16484082e6045c896842261fc345de9fb2e620fd2a2c7af3a93a` | 25,146 |

Ports built from these files: `sysutils/p5-File-Which`.

Packages: p5-File-Which 1.27. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
