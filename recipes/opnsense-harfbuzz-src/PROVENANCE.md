# opnsense-harfbuzz-src: provenance

The upstream source files of `print/harfbuzz` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/print/harfbuzz) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `harfbuzz-13.2.1.tar.xz` | `6695da3eb7e1be0aa3092fe4d81433a33b47f4519259c759d729e3a9a55c1429` | 19,508,960 |

Ports built from these files: `print/harfbuzz`, `print/harfbuzz-icu`.

Packages: harfbuzz 13.2.1, harfbuzz-icu 13.2.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
