# opnsense-py-argcomplete-src: provenance

The upstream source files of `devel/py-argcomplete` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-argcomplete) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `argcomplete-3.6.3.tar.gz` | `62e8ed4fd6a45864acc8235409461b72c9a28ee785a2011cc5eb78318786c89c` | 73,754 |

Ports built from these files: `devel/py-argcomplete`.

Packages: py313-argcomplete 3.6.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
