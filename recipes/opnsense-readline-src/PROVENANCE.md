# opnsense-readline-src: provenance

The upstream source files of `devel/readline` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/readline) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `readline-8.3.tar.gz` | `fe5383204467828cd495ee8d1d3c037a7eba1389c22bc6a041f627976f9061cc` | 3,419,642 |
| `readline83-001` | `21f0a03106dbe697337cd25c70eb0edbaa2bdb6d595b45f83285cdd35bac84de` | 1,846 |
| `readline83-002` | `e27364396ba9f6debf7cbaaf1a669e2b2854241ae07f7eca74ca8a8ba0c97472` | 1,613 |
| `readline83-003` | `72dee13601ce38f6746eb15239999a7c56f8e1ff5eb1ec8153a1f213e4acdb29` | 2,284 |

Ports built from these files: `devel/readline`.

Packages: readline 8.3.3. In the OPNsense 26.7 nano image: readline 8.3.3.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
