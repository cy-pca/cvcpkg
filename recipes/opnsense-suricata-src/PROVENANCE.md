# opnsense-suricata-src: provenance

The upstream source files of `opnsense/suricata` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/suricata) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `suricata-8.0.6.tar.gz` | `b264584edda4a3b2b462050099c7c54f4f35ac0c7164e41084be9b216c090f8c` | 44,411,503 |

Ports built from these files: `opnsense/suricata`.

Packages: suricata 8.0.6. In the OPNsense 26.7 nano image: suricata 8.0.6.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
