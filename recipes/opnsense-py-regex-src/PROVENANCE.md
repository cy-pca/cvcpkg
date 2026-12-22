# opnsense-py-regex-src: provenance

The upstream source files of `textproc/py-regex` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-regex) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `regex-2026.5.9.tar.gz` | `a8234aa23ec39894bfe4a3f1b85616a7032481964a13ac6fc9f10de4f6fca270` | 416,074 |

Ports built from these files: `textproc/py-regex`.

Packages: py313-regex 2026.5.9. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
