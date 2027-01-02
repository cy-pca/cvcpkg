# opnsense-installer-src: provenance

The upstream source files of `opnsense/installer` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/opnsense/installer) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `opnsense-installer-26.7_GH0.tar.gz` | `b6aafa17176951a5740c528a135bdab709a3621dcc2208e4a107d2244f7aef97` | 24,514 |

Ports built from these files: `opnsense/installer`.

Packages: opnsense-installer 26.7. In the OPNsense 26.7 nano image: opnsense-installer 26.7.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
