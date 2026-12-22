# opnsense-libinotify-src: provenance

The upstream source files of `devel/libinotify` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/libinotify) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `libinotify-20240724.tar.gz` | `5cc3fb7af407b17b7daa871cc98bb882716c4b5c296fadfb66bfe86c37cc599c` | 462,788 |

Ports built from these files: `devel/libinotify`.

Packages: libinotify 20240724_3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
