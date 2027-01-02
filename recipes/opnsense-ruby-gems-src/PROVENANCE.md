# opnsense-ruby-gems-src: provenance

The upstream source files of `devel/ruby-gems` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/ruby-gems) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `ruby/rubygems-4.0.15.tgz` | `ec63459a0746d6e33804c0d6cbbcd1bcc6359f44fcada267b0f489cc84083687` | 981,547 |

Ports built from these files: `devel/ruby-gems`.

Packages: ruby33-gems 4.0.15. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
