# opnsense-py-semver-src: provenance

The upstream source files of `devel/py-semver` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-semver) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `semver-3.0.4.tar.gz` | `afc7d8c584a5ed0a11033af086e8af226a9c0b206f313e0301f8dd7b6b589602` | 269,730 |

Ports built from these files: `devel/py-semver`.

Packages: py313-semver 3.0.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
