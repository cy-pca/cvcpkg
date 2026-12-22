# opnsense-apr1-src: provenance

The upstream source files of `devel/apr1` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/apr1) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `apr-1.7.6.tar.bz2` | `49030d92d2575da735791b496dc322f3ce5cff9494779ba8cc28c7f46c5deb32` | 899,670 |
| `apr-util-1.6.3.tar.bz2` | `a41076e3710746326c3945042994ad9a4fcac0ce0277dd8fea076fec3c9772b5` | 432,692 |

Ports built from these files: `devel/apr1`.

Packages: apr 1.7.6.1.6.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
