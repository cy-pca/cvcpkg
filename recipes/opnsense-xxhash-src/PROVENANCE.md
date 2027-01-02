# opnsense-xxhash-src: provenance

The upstream source files of `devel/xxhash` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/xxhash) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Cyan4973-xxHash-v0.8.3_GH0.tar.gz` | `aae608dfe8213dfd05d909a57718ef82f30722c392344583d3f39050c7f29a80` | 1,147,630 |

Ports built from these files: `devel/xxhash`.

Packages: xxhash 0.8.3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
