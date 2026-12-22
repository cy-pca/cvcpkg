# opnsense-iso8879-src: provenance

The upstream source files of `textproc/iso8879` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/iso8879) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `isoENTS.zip` | `dce4359a3996ed2fd33ad5eaa11a9bcfc24b5b06992e24295132b06db19a99b2` | 20,510 |

Ports built from these files: `textproc/iso8879`.

Packages: iso8879 1986_3. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
