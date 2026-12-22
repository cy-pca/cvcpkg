# opnsense-py-typer-src: provenance

The upstream source files of `devel/py-typer` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-typer) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `typer-0.25.1.tar.gz` | `9616eb8853a09ffeabab1698952f33c6f29ffdbceb4eaeecf571880e8d7664cc` | 122,276 |

Ports built from these files: `devel/py-typer`.

Packages: py313-typer 0.25.1_1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
