# opnsense-wpa-supplicant-src: provenance

The upstream source files of `security/wpa_supplicant` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/wpa_supplicant) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `wpa_supplicant-2.11.tar.gz` | `912ea06f74e30a8e36fbb68064d6cdff218d8d591db0fc5d75dee6c81ac7fc0a` | 3,841,433 |

Ports built from these files: `security/wpa_supplicant`.

Packages: wpa_supplicant 2.11_7. In the OPNsense 26.7 nano image: wpa_supplicant 2.11_7.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
