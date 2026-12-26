# opnsense-ruby33-src: provenance

The upstream source files of `lang/ruby33` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/ruby33) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ruby/ruby-3.3.11.tar.xz` | `9116bb2e313203bd78cd3e8dc09284d34b2645f725877623a7185bf3807c8ca3` | 15,879,844 |

Ports built from these files: `lang/ruby33`.

Packages: ruby 3.3.11_1,1. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
