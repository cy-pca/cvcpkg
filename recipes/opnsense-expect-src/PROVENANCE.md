# opnsense-expect-src: provenance

The upstream source files of `lang/expect` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/expect) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `expect5.45.4.tar.gz` | `49a7da83b0bdd9f46d04a04deec19c7767bb9a323e40c4781f89caf760b92c34` | 632,363 |

Ports built from these files: `lang/expect`.

Packages: expect 5.45.4_6,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
