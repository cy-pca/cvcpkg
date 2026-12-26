# opnsense-py-scripttest-src: provenance

The upstream source files of `devel/py-scripttest` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-scripttest) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pypa-scripttest-2.0_GH0.tar.gz` | `21483f4f07db1ba3f127b67e2b7c5b19bea1d2a4d6069006f124a3a3086a9697` | 14,676 |

Ports built from these files: `devel/py-scripttest`.

Packages: py313-scripttest 2.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
