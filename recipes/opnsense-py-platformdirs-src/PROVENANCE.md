# opnsense-py-platformdirs-src: provenance

The upstream source files of `devel/py-platformdirs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-platformdirs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `platformdirs-4.9.2.tar.gz` | `9a33809944b9db043ad67ca0db94b14bf452cc6aeaac46a88ea55b26e2e9d291` | 28,394 |

Ports built from these files: `devel/py-platformdirs`.

Packages: py313-platformdirs 4.9.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
