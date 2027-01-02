# opnsense-py-tempora-src: provenance

The upstream source files of `devel/py-tempora` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-tempora) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `tempora-5.9.0.tar.gz` | `66e6ddee320c38f4b253a7d8039337424c699916451b9271e0ccce770a4e8f62` | 24,490 |

Ports built from these files: `devel/py-tempora`.

Packages: py313-tempora 5.9.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
