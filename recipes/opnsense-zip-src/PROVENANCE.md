# opnsense-zip-src: provenance

The upstream source files of `archivers/zip` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/zip) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `zip30.tar.gz` | `f0e8bb1f9b7eb0b01285495a2699df3a4b766784c1765a8f1aeedf63c0806369` | 1,118,845 |

Ports built from these files: `archivers/zip`.

Packages: zip 3.0_5. In the OPNsense 26.7 nano image: zip 3.0_5.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
