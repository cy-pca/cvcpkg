# opnsense-py-markdown-src: provenance

The upstream source files of `textproc/py-markdown` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-markdown) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `markdown-3.10.2.tar.gz` | `994d51325d25ad8aa7ce4ebaec003febcce822c3f8c911e3b17c52f7f589f950` | 368,805 |

Ports built from these files: `textproc/py-markdown`.

Packages: py313-markdown 3.10.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
