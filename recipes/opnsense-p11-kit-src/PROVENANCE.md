# opnsense-p11-kit-src: provenance

The upstream source files of `security/p11-kit` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/p11-kit) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `p11-kit-0.26.2.tar.xz` | `09fd9f44da4813a3141e73d5e7cf7008e5660d0405f13d56c15e1da9dcecf828` | 1,069,216 |

Ports built from these files: `security/p11-kit`.

Packages: p11-kit 0.26.2. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
