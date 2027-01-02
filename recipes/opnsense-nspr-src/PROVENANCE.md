# opnsense-nspr-src: provenance

The upstream source files of `devel/nspr` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/nspr) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `nspr-4.39.tar.gz` | `bbd02ee87a55676063a63e5bc819e0227de2666b47307b2a0134414cdf42368e` | 1,014,093 |

Ports built from these files: `devel/nspr`.

Packages: nspr 4.39. In the OPNsense 26.7 nano image: nspr 4.39.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
