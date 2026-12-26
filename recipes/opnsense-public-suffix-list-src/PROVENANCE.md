# opnsense-public-suffix-list-src: provenance

The upstream source files of `dns/public_suffix_list` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/dns/public_suffix_list) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `publicsuffix-list-20260613-9186eee_GH0.tar.gz` | `b1fb787d7ebbb1129f007b399833b6d1ae2627993be56b6bd164eafadde47b4d` | 302,450 |

Ports built from these files: `dns/public_suffix_list`.

Packages: public_suffix_list 20260613. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
