# opnsense-py-certifi-src: provenance

The upstream source files of `security/py-certifi` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/py-certifi) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `certifi-2026.5.20.tar.gz` | `69dea482ab64caa7b9f6aba1c6bf48bb6a5448d1c0f1b17ab42ad8c763a5344d` | 135,422 |

Ports built from these files: `security/py-certifi`.

Packages: py313-certifi 2026.5.20. In the OPNsense 26.7 nano image: py313-certifi 2026.5.20.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
