# opnsense-py-jq-src: provenance

The upstream source files of `textproc/py-jq` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/textproc/py-jq) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `jq-1.11.0.tar.gz` | `4ad5cafd793b6ae5e4919e2202bb579c46ec097e26e5fdaa2c3cfd760f46ce7d` | 2,029,780 |
| `mwilliamson-jq.py-1.11.0_GH0.tar.gz` | `4ad5cafd793b6ae5e4919e2202bb579c46ec097e26e5fdaa2c3cfd760f46ce7d` | 2,029,780 |

Ports built from these files: `textproc/py-jq`.

Packages: py313-jq 1.11.0. In the OPNsense 26.7 nano image: py313-jq 1.11.0.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
