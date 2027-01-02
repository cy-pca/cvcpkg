# opnsense-py-zopfli-src: provenance

The upstream source files of `archivers/py-zopfli` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/archivers/py-zopfli) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `zopfli-0.4.2.tar.gz` | `a75e646fed3a2a42a82e69a81644009189c8ab4271691f020d52da8630d0580e` | 179,062 |

Ports built from these files: `archivers/py-zopfli`.

Packages: py313-zopfli 0.4.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
