# opnsense-p5-file-homedir-src: provenance

The upstream source files of `devel/p5-File-HomeDir` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/p5-File-HomeDir) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `File-HomeDir-1.006.tar.gz` | `593737c62df0f6dab5d4122e0b4476417945bb6262c33eedc009665ef1548852` | 35,855 |

Ports built from these files: `devel/p5-File-HomeDir`.

Packages: p5-File-HomeDir 1.006. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
