# opnsense-gpgmepp-src: provenance

The upstream source files of `security/gpgmepp` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/gpgmepp) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `gpgmepp-2.1.0.tar.xz` | `57f804468f0204504b172c6b139cb05124b4263be7ad514932c7c4c5062a16e2` | 123,124 |

Ports built from these files: `security/gpgmepp`.

Packages: gpgmepp 2.1.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
