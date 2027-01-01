#!/usr/bin/env bash
# trace.sh PREFIX OUT — run programs from a consumer prefix under strace and
# list every path under /tmp/cvcpkg-builder (or a cvcpkg-* scratch dir) they
# try to open, stat, exec or connect to.  Nothing is created there.
set -u
P=$1
OUT=$2
mkdir -p "$OUT"
export LD_LIBRARY_PATH=
export HOME="$OUT/home" XDG_RUNTIME_DIR="$OUT/xdg"
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"
unset PKG_CONFIG_PATH PKG_CONFIG_LIBDIR GIO_MODULE_DIR GST_PLUGIN_SYSTEM_PATH KRB5_CONFIG FONTCONFIG_FILE

t() {
    local name=$1
    shift
    timeout 20 strace -f -qq -e trace=%file,execve,connect -o "$OUT/$name.strace" "$@" > /dev/null 2>&1 < /dev/null
    grep -o -E '/(tmp/cvcpkg-builder|home/joe/cvcpkg-work)/[^"]*' "$OUT/$name.strace" | sort -u > "$OUT/$name.paths"
    echo "== $name: $(wc -l < "$OUT/$name.paths") path(s)"
    sed 's/^/   /' "$OUT/$name.paths" | head -12
}

printf 'P6\n1 1\n255\n\0\0\0' > "$OUT/in.ppm"
t gio            "$P/bin/gio" info "$OUT/in.ppm"
t gst-inspect    "$P/bin/gst-inspect-1.0" coreelements
t klist          "$P/bin/klist"
t fc-list        "$P/bin/fc-list"
t xmllint        "$P/bin/xmllint" --catalogs --noout "$OUT/in.ppm"
t gdk-pixbuf     "$P/bin/gdk-pixbuf-thumbnailer" -s 8 "$OUT/in.ppm" "$OUT/out.png"
t aplay          "$P/bin/aplay" -L
t pw-cli         "$P/bin/pw-cli" info 0
t tput           env TERM=xterm-256color "$P/bin/tput" colors
t openssl-legacy "$P/bin/openssl" list -providers -provider legacy
t nginx          "$P/bin/nginx" -t
t pkg-config     "$P/bin/pkg-config" --cflags zzz-nonexistent
t pkgconf        "$P/bin/pkgconf" --cflags zzz-nonexistent
t mstconfig      "$P/bin/mstconfig" -h
t pactl          "$P/bin/pactl" info
t jack_lsp       "$P/bin/jack_lsp"
t gettext        env LANGUAGE=de LANG=de_DE.UTF-8 "$P/bin/gettext" -d gettext-runtime hello
t magick         "$P/bin/magick" -list configure
t eglinfo        "$P/bin/eglinfo" -B
t asn1Coding     "$P/bin/asn1Coding" --version
