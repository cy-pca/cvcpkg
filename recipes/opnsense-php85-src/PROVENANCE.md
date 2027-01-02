# opnsense-php85-src: provenance

The upstream source files of `lang/php85` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/lang/php85) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `php-8.5.8.tar.xz` | `58910198d19e873048fe87cdfe16bc790025417ede3d1651bfa1c4b533d573f2` | 14,410,156 |

Ports built from these files: `archivers/php85-zlib`, `converters/php85-mbstring`, `databases/php85-pdo`, `databases/php85-sqlite3`, `devel/php85-gettext`, `devel/php85-pcntl`, `ftp/php85-curl`, `lang/php85`, `net/php85-ldap`, `net/php85-sockets`, `security/php85-filter`, `textproc/php85-ctype`, `textproc/php85-dom`, `textproc/php85-simplexml`, `textproc/php85-xml`, `www/php85-session`.

Packages: php85 8.5.8, php85-ctype 8.5.8, php85-curl 8.5.8, php85-dom 8.5.8, php85-filter 8.5.8, php85-gettext 8.5.8, php85-ldap 8.5.8, php85-mbstring 8.5.8, php85-pcntl 8.5.8, php85-pdo 8.5.8, php85-session 8.5.8, php85-simplexml 8.5.8, php85-sockets 8.5.8, php85-sqlite3 8.5.8, php85-xml 8.5.8, php85-zlib 8.5.8. In the OPNsense 26.7 nano image: php85 8.5.8, php85-ctype 8.5.8, php85-curl 8.5.8, php85-dom 8.5.8, php85-filter 8.5.8, php85-gettext 8.5.8, php85-ldap 8.5.8, php85-mbstring 8.5.8, php85-pcntl 8.5.8, php85-pdo 8.5.8, php85-session 8.5.8, php85-simplexml 8.5.8, php85-sockets 8.5.8, php85-sqlite3 8.5.8, php85-xml 8.5.8, php85-zlib 8.5.8.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
