# opnsense-libnghttp2-src: provenance

The upstream source files of `www/libnghttp2` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/www/libnghttp2) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `nghttp2-1.69.0.tar.xz` | `1fb324b6ec2c56f6bde0658f4139ffd8209fa9e77ce98fd7a5f63af8d0e508ad` | 1,696,336 |

Ports built from these files: `www/libnghttp2`.

Packages: libnghttp2 1.69.0. In the OPNsense 26.7 nano image: libnghttp2 1.69.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
