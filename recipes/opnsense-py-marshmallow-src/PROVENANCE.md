# opnsense-py-marshmallow-src: provenance

The upstream source files of `devel/py-marshmallow` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-marshmallow) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `marshmallow-3.26.2.tar.gz` | `bbe2adb5a03e6e3571b573f42527c6fe926e17467833660bebd11593ab8dfd57` | 222,095 |

Ports built from these files: `devel/py-marshmallow`.

Packages: py313-marshmallow 3.26.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
