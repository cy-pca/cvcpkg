# opnsense-py-build-src: provenance

The upstream source files of `devel/py-build` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-build) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `build-1.5.0.tar.gz` | `302c22c3ba2a0fd5f3911918651341ebb3896176cbdec15bd421f80b1afc7647` | 89,796 |

Ports built from these files: `devel/py-build`.

Packages: py313-build 1.5.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
