# opnsense-py-aiofiles-src: provenance

The upstream source files of `devel/py-aiofiles` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-aiofiles) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `aiofiles-23.2.1.tar.gz` | `84ec2218d8419404abcb9f0c02df3f34c6e0a68ed41072acfb1cef5cbc29051a` | 32,072 |

Ports built from these files: `devel/py-aiofiles`.

Packages: py313-aiofiles 23.2.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
