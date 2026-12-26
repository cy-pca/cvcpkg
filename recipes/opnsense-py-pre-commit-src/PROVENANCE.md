# opnsense-py-pre-commit-src: provenance

The upstream source files of `devel/py-pre-commit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pre-commit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pre_commit-4.6.0.tar.gz` | `718d2208cef53fdc38206e40524a6d4d9576d103eb16f0fec11c875e7716e9d9` | 198,525 |

Ports built from these files: `devel/py-pre-commit`.

Packages: py313-pre-commit 4.6.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
