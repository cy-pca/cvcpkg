# opnsense-py-mkdocstrings-src: provenance

The upstream source files of `textproc/py-mkdocstrings` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocstrings) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocstrings-1.0.4.tar.gz` | `3969a6515b77db65fd097b53c1b7aa4ae840bd71a2ee62a6a3e89503446d7172` | 100,088 |

Ports built from these files: `textproc/py-mkdocstrings`.

Packages: py313-mkdocstrings 1.0.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
