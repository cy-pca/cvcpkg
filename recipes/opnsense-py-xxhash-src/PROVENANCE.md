# opnsense-py-xxhash-src: provenance

The upstream source files of `devel/py-xxhash` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-xxhash) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `xxhash-3.7.0.tar.gz` | `6cc4eefbb542a5d6ffd6d70ea9c502957c925e800f998c5630ecc809d6702bae` | 82,022 |

Ports built from these files: `devel/py-xxhash`.

Packages: py313-xxhash 3.7.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
