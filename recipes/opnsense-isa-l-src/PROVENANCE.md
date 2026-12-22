# opnsense-isa-l-src: provenance

The upstream source files of `devel/isa-l` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/isa-l) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `intel-isa-l-v2.32.0_GH0.tar.gz` | `7a194ff80d0f7e20615c497654e8a51b0184d0c79e2e265c7f555f52a26a05a4` | 842,403 |

Ports built from these files: `devel/isa-l`.

Packages: isa-l 2.32.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
