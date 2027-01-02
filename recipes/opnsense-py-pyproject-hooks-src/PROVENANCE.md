# opnsense-py-pyproject-hooks-src: provenance

The upstream source files of `devel/py-pyproject-hooks` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-pyproject-hooks) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `pyproject_hooks-1.2.0.tar.gz` | `1e859bd5c40fae9448642dd871adf459e5e2084186e8d2c2a79a824c970da1f8` | 19,228 |

Ports built from these files: `devel/py-pyproject-hooks`.

Packages: py313-pyproject-hooks 1.2.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
