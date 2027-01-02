# opnsense-choparp-src: provenance

The upstream source files of `net-mgmt/choparp` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/net-mgmt/choparp) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `quinot-choparp-release-20150613_GH0.tar.gz` | `141cad384dc42f094d0c9a1fd49440adc1bf7f19c1cce122091374d8ca261f19` | 6,506 |

Ports built from these files: `net-mgmt/choparp`.

Packages: choparp 20150613_1. In the OPNsense 26.7 nano image: choparp 20150613_1.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
