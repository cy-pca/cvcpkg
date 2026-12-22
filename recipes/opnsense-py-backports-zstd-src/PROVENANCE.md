# opnsense-py-backports-zstd-src: provenance

The upstream source files of `devel/py-backports.zstd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-backports.zstd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `backports_zstd-1.5.0.tar.gz` | `a5e622a82eb183b4fbe18032755ce0a15fa9a82f2adb9b621620b91247aaedb7` | 998,556 |

Ports built from these files: `devel/py-backports.zstd`.

Packages: py313-backports.zstd 1.5.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
