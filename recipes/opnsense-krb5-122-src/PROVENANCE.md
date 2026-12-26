# opnsense-krb5-122-src: provenance

The upstream source files of `security/krb5-122` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/security/krb5-122) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `krb5-1.22.2.tar.gz` | `3243ffbc8ea4d4ac22ddc7dd2a1dc54c57874c40648b60ff97009763554eaf13` | 8,747,729 |

Ports built from these files: `security/krb5`.

Packages: krb5 1.22.2_2. In the OPNsense 26.7 nano image: krb5 1.22.2_2.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
