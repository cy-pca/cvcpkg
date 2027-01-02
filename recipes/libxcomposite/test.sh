#!/usr/bin/env bash
# recipes/libxcomposite/test.sh — check the installed libXcomposite from a copy of
# the prefix moved somewhere else, so nothing can come from where it was built:
#   - the header, library, xcomposite.pc and man pages are there, and xcomposite.pc
#     is version 0.4.7 and names no absolute install directory;
#   - a consumer built with the flags the copy's xcomposite.pc gives runs with no
#     X server and gets the header's XCOMPOSITE_VERSION from XCompositeVersion();
#   - a shared bundle's consumer loads the moved copy's libXcomposite.so.1, which
#     needs only libX11, libXfixes and libc and has only $ORIGIN RUNPATH entries.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=0.4.7
echo "-- libxcomposite test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in include/X11/extensions/Xcomposite.h lib/pkgconfig/xcomposite.pc \
         share/man/man3/Xcomposite.3; do
    test -f "${P}/${f}" || fail "${f} missing"
done
if [[ -e "${P}/lib/libXcomposite.so.1" ]]; then
    link=shared
elif [[ -f "${P}/lib/libXcomposite.a" ]]; then
    link=static
else
    fail "neither lib/libXcomposite.so.1 nor lib/libXcomposite.a installed"
fi
grep -q "^Version: ${VERSION}\$" "${P}/lib/pkgconfig/xcomposite.pc" \
    || fail "xcomposite.pc is not version ${VERSION}"
if grep -q -F -- "${P}" "${P}/lib/pkgconfig/xcomposite.pc"; then
    fail "xcomposite.pc names the install directory ${P}"
fi
[[ -z "$(find "${P}" -name '*.la')" ]] || fail "libtool archives installed"
ok "header, xcomposite.pc (${VERSION}), man pages and the ${link} library present"

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"

# xcomposite.pc requires x11, xfixes and xorgproto's .pc files, which are in the
# deps prefix; the copy's own directory comes first so its xcomposite.pc answers.
_pcpath="${M}/lib/pkgconfig"
for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
    [[ -n "${d}" ]] || continue
    _pcpath="${_pcpath}:${d}/lib/pkgconfig:${d}/share/pkgconfig"
done
pc() { PKG_CONFIG_LIBDIR="${_pcpath}" PKG_CONFIG_PATH="" pkg-config "$@"; }
v="$(pc --modversion xcomposite)" || fail "pkg-config cannot read the copy's xcomposite.pc"
[[ "${v}" == "${VERSION}" ]] || fail "pkg-config says xcomposite ${v}, not ${VERSION}"
_static=()
[[ "${link}" == static ]] && _static=(--static)
read -r -a cflags <<<"$(pc --cflags xcomposite)"
read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs xcomposite)"
ok "pkg-config reads the copy's xcomposite.pc: ${cflags[*]} ${libs[*]}"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <X11/Xlib.h>
#include <X11/extensions/Xcomposite.h>

int main(void)
{
    int v = XCompositeVersion();
    printf("XCompositeVersion() = %d, header XCOMPOSITE_VERSION = %d\n", v, XCOMPOSITE_VERSION);
    if (v != XCOMPOSITE_VERSION || v < 400 || v >= 500)
        return 1;
    return 0;
}
C

mkdir -p "${M}/bin"
"${CC_BIN}" -O2 -Wall -Werror "${cflags[@]}" "${T}/check.c" -o "${M}/bin/xcomposite-check" \
    "${libs[@]}" -Wl,-rpath,'$ORIGIN/../lib' \
    ${CVC_DEPS_PREFIX:+"-Wl,-rpath,${CVC_DEPS_PREFIX}/lib"} \
    || fail "the consumer does not build against the copy's libXcomposite"
ok "a consumer builds against the copy's header and ${link} library"

mv "${M}" "${T}/moved"
M="${T}/moved"
out="$(env -u LD_LIBRARY_PATH -u LD_PRELOAD -u DISPLAY "${M}/bin/xcomposite-check" 2>&1)" \
    || fail "the consumer, from the moved copy:"$'\n'"${out}"
ok "${out}"

if [[ "${link}" == shared ]]; then
    resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/xcomposite-check" \
        | sed -n 's/^[[:space:]]*libXcomposite\.so\.1 => \([^ ]*\).*/\1/p')"
    [[ -n "${resolved}" ]] || fail "the consumer does not load libXcomposite.so.1"
    [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "$(cd "${M}/lib" && pwd -P)" ]] \
        || fail "the consumer loads libXcomposite from '${resolved}', not the moved prefix"
    ok "the consumer loads libXcomposite.so.1 from the moved prefix"

    lib="$(readlink -f "${M}/lib/libXcomposite.so.1")"
    dyn="$(readelf -d "${lib}")"
    soname="$(sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    [[ "${soname}" == "libXcomposite.so.1" ]] || fail "SONAME is '${soname}', not libXcomposite.so.1"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        case "${n}" in
            libX11.so.6|libXfixes.so.3|libc.so.6|ld-linux*.so.*) ;;
            *) fail "libXcomposite.so.1 needs ${n}" ;;
        esac
    done
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] \
            || fail "libXcomposite.so.1 has the RUNPATH entry '${e}'"
    done
    ok "libXcomposite.so.1 needs ${needed//$'\n'/ }; RUNPATH '${rpath}'"
fi

echo "-- libxcomposite test passed --"
