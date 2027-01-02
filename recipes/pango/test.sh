#!/usr/bin/env bash
# recipes/pango/test.sh — check the installed Pango from a copy of the prefix
# moved somewhere else, so nothing can come from where it was built:
#   - pango.pc is version 1.56.3 and names no absolute install directory;
#   - a consumer built with the copy's pango flags runs, with the header's
#     version, and finds text direction (fribidi) without any font;
#   - the deprecated pango_get_sysconf_subdirectory() and
#     pango_get_lib_subdirectory() (relocatable-sysconf-and-lib-dirs.patch)
#     name the copy's etc/pango and lib/pango, and PANGO_SYSCONFDIR /
#     PANGO_LIBDIR still win.
# Unix only: Windows' side of the patch (the DLL's package directory) is not
# exercised here.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=1.56.3
echo "-- pango test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

if [[ "${CVC_PLATFORM:-}" == windows ]]; then
    echo "  SKIP: Unix only"
    exit 0
fi

grep -q "^Version: ${VERSION}\$" "${P}/lib/pkgconfig/pango.pc" || fail "pango.pc is not version ${VERSION}"
for pc in "${P}"/lib/pkgconfig/pango*.pc; do
    if grep -q -F -- "${P}" "${pc}"; then fail "${pc##*/} names the install directory ${P}"; fi
done
# libpango-1.0.so.0 (Linux, FreeBSD, NetBSD), .so.<major>.<minor> (OpenBSD),
# libpango-1.0.0.dylib (macOS).
shopt -s nullglob
shared=("${P}"/lib/libpango-1.0.so.* "${P}"/lib/libpango-1.0.*dylib)
shopt -u nullglob
if (( ${#shared[@]} )); then
    link=shared
elif [[ -f "${P}/lib/libpango-1.0.a" ]]; then
    link=static
else
    fail "no libpango-1.0 installed"
fi
ok "pango.pc (${VERSION}) and the ${link} library present"

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="$(cd "${T}/copy" && pwd -P)"

# pango.pc requires glib, harfbuzz, cairo, ... from the deps prefix; the copy's
# own directory comes first so its pango*.pc answer.
_pcpath="${M}/lib/pkgconfig"
_libpath="${M}/lib"
for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
    [[ -n "${d}" ]] || continue
    _pcpath="${_pcpath}:${d}/lib/pkgconfig:${d}/libdata/pkgconfig:${d}/share/pkgconfig"
    _libpath="${_libpath}:${d}/lib"
done
pc() { PKG_CONFIG_LIBDIR="${_pcpath}" PKG_CONFIG_PATH="" pkg-config "$@"; }
v="$(pc --modversion pango)" || fail "pkg-config cannot read the copy's pango.pc"
[[ "${v}" == "${VERSION}" ]] || fail "pkg-config says pango ${v}, not ${VERSION}"
_static=()
[[ "${link}" == static ]] && _static=(--static)
read -r -a cflags <<<"$(pc --cflags pango)"
read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs pango)"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <string.h>
#include <pango/pango.h>

/* Exported, but declared only in pango's private pango-utils-private.h. */
const char *pango_get_sysconf_subdirectory (void);
const char *pango_get_lib_subdirectory (void);

int main(int argc, char **argv)
{
    if (argc > 1 && strcmp (argv[1], "dirs") == 0) {
        printf ("%s\n%s\n", pango_get_sysconf_subdirectory (), pango_get_lib_subdirectory ());
        return 0;
    }
    /* "shalom" in Hebrew letters: right to left. */
    PangoDirection ltr = pango_find_base_dir ("cvcpkg", -1);
    PangoDirection rtl = pango_find_base_dir ("\xd7\xa9\xd7\x9c\xd7\x95\xd7\x9d", -1);

    printf ("pango %s, header %s, directions %d %d\n",
            pango_version_string (), PANGO_VERSION_STRING, ltr, rtl);
    return (strcmp (pango_version_string (), PANGO_VERSION_STRING) == 0 &&
            ltr == PANGO_DIRECTION_LTR && rtl == PANGO_DIRECTION_RTL) ? 0 : 1;
}
C
"${CC_BIN}" -o "${T}/check" "${T}/check.c" "${cflags[@]}" "${libs[@]}" || fail "consumer did not build"
run() { LD_LIBRARY_PATH="${_libpath}" DYLD_LIBRARY_PATH="${_libpath}" "${T}/check" "$@"; }
out="$(run)" || fail "consumer failed: ${out}"
ok "consumer built against the copy: ${out}"

if [[ "${link}" == shared ]]; then
    dirs="$(run dirs)"
    want="${M}/etc/pango
${M}/lib/pango"
    [[ "${dirs}" == "${want}" ]] || fail "deprecated dirs are
${dirs}
want
${want}"
    ok "pango_get_sysconf_subdirectory() / pango_get_lib_subdirectory() name the copy's etc/pango and lib/pango"
    dirs="$(PANGO_SYSCONFDIR=/x/etc PANGO_LIBDIR=/x/lib run dirs)"
    [[ "${dirs}" == "/x/etc/pango
/x/lib/pango" ]] || fail "PANGO_SYSCONFDIR / PANGO_LIBDIR ignored: ${dirs}"
    ok "PANGO_SYSCONFDIR and PANGO_LIBDIR still win"
fi

echo "-- pango test passed --"
