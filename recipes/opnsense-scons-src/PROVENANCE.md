# opnsense-scons-src: provenance

The upstream source files of `devel/scons` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/scons) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `scons-4.10.1.tar.gz` | `99c0e94a42a2c1182fa6859b0be697953db07ba936ecc9817ae0d218ced20b15` | 3,258,403 |

Ports built from these files: `devel/scons`.

Packages: scons-py313 4.10.1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
