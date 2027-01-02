# opnsense-gsed-src: provenance

The upstream source files of `textproc/gsed` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/gsed) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `sed-4.10.tar.xz` | `b8e72182b2ec96a3574e2998c47b7aaa64cc20ce000d8e9ac313cc07cecf28c7` | 1,732,800 |

Ports built from these files: `textproc/gsed`.

Packages: gsed 4.10. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
