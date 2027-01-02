# opnsense-py-id-src: provenance

The upstream source files of `devel/py-id` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-id) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `id-1.6.1.tar.gz` | `d0732d624fb46fd4e7bc4e5152f00214450953b9e772c182c1c22964def1a069` | 18,088 |

Ports built from these files: `devel/py-id`.

Packages: py313-id 1.6.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
