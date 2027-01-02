# opnsense-py-dbus-src: provenance

The upstream source files of `devel/py-dbus` as OPNsense 26.7 builds it: [opnsense/ports](https://github.com/opnsense/ports/tree/77a853b157a3afb62db0d28200894f072d0f7c95/devel/py-dbus) at `77a853b157a3afb62db0d28200894f072d0f7c95`, whose `distinfo` pins each file below by sha256 and size. The files are unmodified; the build fetched each from the first URL in distfiles.tsv that gave those exact bytes.

| File | sha256 | Bytes |
|---|---|---|
| `dbus-python-1.4.0.tar.xz` | `c36b28f10ffcc8f1f798aca973bcc132f91f33eb9b6b8904381b4077766043d5` | 168,268 |

Ports built from these files: `devel/py-dbus`.

Packages: py313-dbus 1.4.0. In the OPNsense 26.7 nano image: none; build-only.

Check them: `sha256sum` each file against the table, or against the port's distinfo at that commit. The port's Makefile and the patches it applies are in opnsense-ports-src.
