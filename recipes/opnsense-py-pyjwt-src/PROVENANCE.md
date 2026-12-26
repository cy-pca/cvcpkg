# opnsense-py-pyjwt-src: provenance

The upstream source files of `www/py-pyjwt` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/py-pyjwt) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyjwt-2.13.0.tar.gz` | `41571c89ca91598c79e8ef18a2d07367d4810fbbd6f637794879baf1b7703423` | 107,515 |

Ports built from these files: `www/py-pyjwt`.

Packages: py313-pyjwt 2.13.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
