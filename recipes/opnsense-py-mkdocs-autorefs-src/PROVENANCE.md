# opnsense-py-mkdocs-autorefs-src: provenance

The upstream source files of `textproc/py-mkdocs-autorefs` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-mkdocs-autorefs) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `mkdocs_autorefs-1.4.4.tar.gz` | `d54a284f27a7346b9c38f1f852177940c222da508e66edc816a0fa55fc6da197` | 56,588 |

Ports built from these files: `textproc/py-mkdocs-autorefs`.

Packages: py313-mkdocs-autorefs 1.4.4. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
