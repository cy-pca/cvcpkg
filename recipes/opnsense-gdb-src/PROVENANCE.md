# opnsense-gdb-src: provenance

The upstream source files of `devel/gdb` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/gdb) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `bsdjhb-libcxx-gdbpy-4bb8585_GH0.tar.gz` | `f182d52b7a88260846ce65a451e9631a04dceaeb738889156e1168fa351306ea` | 6,234 |
| `gdb-15.1.tar.xz` | `38254eacd4572134bca9c5a5aa4d4ca564cbbd30c369d881f733fb6b903354f2` | 24,295,712 |

Ports built from these files: `devel/gdb`.

Packages: gdb 15.1_4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
