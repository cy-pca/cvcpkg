# opnsense-mpd5-src: provenance

The upstream source files of `net/mpd5` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/mpd5) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mpd5/mpd-5.9.tar.gz` | `1f2cda9b3e610713f94e90f3826bbb0d638c6fb678986b1eaa9cd9930b0d66ba` | 627,566 |

Ports built from these files: `net/mpd5`.

Packages: mpd5 5.9_19. In the OPNsense 26.7 nano image: mpd5 5.9_19.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
