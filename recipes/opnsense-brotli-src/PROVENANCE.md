# opnsense-brotli-src: provenance

The upstream source files of `archivers/brotli` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/brotli) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `brotli/1.2.0/google-brotli-v1.2.0_GH0.tar.gz` | `816c96e8e8f193b40151dad7e8ff37b1221d019dbcb9c35cd3fadbfe6477dfec` | 646,315 |
| `brotli/1.2.0/testdata.txz` | `e8624d888f13067e7635353397cf42956bf4ca1382da67f9cec8d43e800deecb` | 3,830,712 |

Ports built from these files: `archivers/brotli`.

Packages: brotli 1.2.0,1. In the OPNsense 26.7 nano image: brotli 1.2.0,1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
