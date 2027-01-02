# opnsense-py-tomlkit-src: provenance

The upstream source files of `textproc/py-tomlkit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-tomlkit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `tomlkit-0.15.0.tar.gz` | `7d1a9ecba3086638211b13814ea79c90dd54dd11993564376f3aa92271f5c7a3` | 161,875 |

Ports built from these files: `textproc/py-tomlkit`.

Packages: py313-tomlkit 0.15.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
