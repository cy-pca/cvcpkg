# opnsense-hostapd-src: provenance

The upstream source files of `net/hostapd` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net/hostapd) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `hostapd-2.11.tar.gz` | `2b3facb632fd4f65e32f4bf82a76b4b72c501f995a4f62e330219fe7aed1747a` | 2,708,343 |

Ports built from these files: `net/hostapd`.

Packages: hostapd 2.11_3. In the OPNsense 26.7 nano image: hostapd 2.11_3.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
