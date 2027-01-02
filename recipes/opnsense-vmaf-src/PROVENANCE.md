# opnsense-vmaf-src: provenance

The upstream source files of `multimedia/vmaf` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/multimedia/vmaf) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `Netflix-vmaf-v3.1.0_GH0.tar.gz` | `80090e29d7fd0db472ddc663513f5be89bc936815e62b767e630c1d627279fe2` | 18,184,375 |

Ports built from these files: `multimedia/vmaf`.

Packages: vmaf 3.1.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
