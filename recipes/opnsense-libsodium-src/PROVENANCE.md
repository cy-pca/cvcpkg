# opnsense-libsodium-src: provenance

The upstream source files of `security/libsodium` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/libsodium) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libsodium-1.0.22.tar.bz2` | `51b93737bf62e8549b0e94dce0fba92169e31c8ecc160883460a9bdaa6d2c298` | 1,653,271 |

Ports built from these files: `security/libsodium`.

Packages: libsodium 1.0.22. In the OPNsense 26.7 nano image: libsodium 1.0.22.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
