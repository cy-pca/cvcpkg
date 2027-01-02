# opnsense-lua54-src: provenance

The upstream source files of `lang/lua54` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/lua54) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `lua-5.4.8.tar.gz` | `4f18ddae154e793e46eeab727c59ef1c0c0c2b744e7b94219710d76f530629ae` | 374,332 |

Ports built from these files: `lang/lua54`.

Packages: lua54 5.4.8. In the OPNsense 26.7 nano image: lua54 5.4.8.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
