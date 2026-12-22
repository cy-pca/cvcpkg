# opnsense-ca-root-nss-src: provenance

The upstream source files of `security/ca_root_nss` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/ca_root_nss) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `nss-3.124.tar.gz` | `80da9f1cbcb267293b2248818d288bc02f874d6a34f1989a2828401d74a0bc9b` | 78,530,189 |

Ports built from these files: `security/ca_root_nss`, `security/nss`.

Packages: ca_root_nss 3.124, nss 3.124. In the OPNsense 26.7 nano image: ca_root_nss 3.124, nss 3.124.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
