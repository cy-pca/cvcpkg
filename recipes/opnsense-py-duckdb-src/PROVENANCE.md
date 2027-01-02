# opnsense-py-duckdb-src: provenance

The upstream source files of `databases/py-duckdb` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/databases/py-duckdb) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `duckdb-1.5.4.tar.gz` | `f9e32f1cdd106793d79d190186bed9e75289d51e68bd9174e47c04bffedeab6f` | 18,046,634 |

Ports built from these files: `databases/py-duckdb`.

Packages: py313-duckdb 1.5.4. In the OPNsense 26.7 nano image: py313-duckdb 1.5.4.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
