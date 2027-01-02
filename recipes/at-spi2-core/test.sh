#!/usr/bin/env bash
# recipes/at-spi2-core/test.sh — check the installed atk, atspi and atk-bridge
# libraries from a copy of the prefix moved somewhere else, so nothing can come
# from where they were built:
#   - the headers, libraries and atk.pc / atspi-2.pc / atk-bridge-2.0.pc are there,
#     at 2.62.2, naming no absolute install directory, and nothing unpackaged
#     (libexec/, share/dbus-1, etc/) was installed;
#   - a consumer built with the flags those .pc files give runs with no session bus:
#     ATK's and atspi's run-time versions, ATK role and state names both ways,
#     atspi role names, and atk-bridge's entry points;
#   - in a shared bundle, the consumer loads all three libraries from the moved copy,
#     each library needs only glib, libdbus-1, X11 (libX11, libXi, libXtst), its
#     siblings and libc, and every RUNPATH entry is $ORIGIN-relative.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=2.62.2
echo "-- at-spi2-core test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in include/atk-1.0/atk/atk.h include/at-spi-2.0/atspi/atspi.h \
         include/at-spi2-atk/2.0/atk-bridge.h lib/pkgconfig/atk.pc \
         lib/pkgconfig/atspi-2.pc lib/pkgconfig/atk-bridge-2.0.pc; do
    test -f "${P}/${f}" || fail "${f} missing"
done
if [[ -e "${P}/lib/libatk-1.0.so.0" ]]; then
    link=shared
    for l in libatk-1.0.so.0 libatspi.so.0 libatk-bridge-2.0.so.0; do
        test -e "${P}/lib/${l}" || fail "lib/${l} missing"
    done
elif [[ -f "${P}/lib/libatk-1.0.a" ]]; then
    link=static
    for l in libatk-1.0.a libatspi.a libatk-bridge-2.0.a; do
        test -f "${P}/lib/${l}" || fail "lib/${l} missing"
    done
else
    fail "neither lib/libatk-1.0.so.0 nor lib/libatk-1.0.a installed"
fi
for pcf in atk atspi-2 atk-bridge-2.0; do
    grep -q "^Version: ${VERSION}\$" "${P}/lib/pkgconfig/${pcf}.pc" || fail "${pcf}.pc is not version ${VERSION}"
    if grep -q -F -- "${P}" "${P}/lib/pkgconfig/${pcf}.pc"; then
        fail "${pcf}.pc names the install directory ${P}"
    fi
done
for d in libexec etc share/dbus-1 share/defaults share/locale lib/systemd lib/gtk-2.0; do
    [[ ! -e "${P}/${d}" ]] || fail "${d} installed (only the libraries are packaged)"
done
ok "headers, the three .pc files (${VERSION}) and the ${link} libraries present; no daemons or session files"

if [[ "${link}" == static ]]; then
    ok "static bundle: no consumer run (glib and libdbus-1 are shared in the deps prefix)"
    echo "-- at-spi2-core test passed (static) --"
    exit 0
fi

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"

# The copy's .pc files first; glib-2.0, dbus-1 and the X11 ones come from the
# deps prefix.  No default search path, so the builder's /usr cannot answer.
_pcpath="${M}/lib/pkgconfig"
for d in "${CVC_DEPS_PREFIX:-}" "${CVC_BUILD_PREFIX:-}"; do
    [[ -n "${d}" ]] || continue
    _pcpath="${_pcpath}:${d}/lib/pkgconfig:${d}/share/pkgconfig"
done
pc() { PKG_CONFIG_LIBDIR="${_pcpath}" PKG_CONFIG_PATH="" pkg-config "$@"; }
for pcf in atk atspi-2 atk-bridge-2.0; do
    v="$(pc --modversion "${pcf}")" || fail "pkg-config cannot read the copy's ${pcf}.pc"
    [[ "${v}" == "${VERSION}" ]] || fail "pkg-config says ${pcf} ${v}, not ${VERSION}"
done
read -r -a cflags <<<"$(pc --cflags atk atspi-2 atk-bridge-2.0)"
read -r -a libs <<<"$(pc --libs atk atspi-2 atk-bridge-2.0)"
ok "pkg-config reads the copy's atk, atspi-2 and atk-bridge-2.0"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <string.h>
#include <atk/atk.h>
#include <atspi/atspi.h>
#include <atk-bridge.h>

static int failures;
#define CHECK(cond, ...) do { if (!(cond)) { fprintf(stderr, "  " __VA_ARGS__); fputc('\n', stderr); failures++; } } while (0)

int main(void)
{
    guint amaj = atk_get_major_version(), amin = atk_get_minor_version(), amic = atk_get_micro_version();
    gint smaj = 0, smin = 0, smic = 0;
    atspi_get_version(&smaj, &smin, &smic);
    printf("atk %u.%u.%u, atspi %d.%d.%d\n", amaj, amin, amic, smaj, smin, smic);
    CHECK(amaj == ATK_MAJOR_VERSION && amin == ATK_MINOR_VERSION && amic == ATK_MICRO_VERSION,
          "atk run-time version differs from the headers' %d.%d.%d", ATK_MAJOR_VERSION, ATK_MINOR_VERSION,
          ATK_MICRO_VERSION);
    CHECK(amaj == 2 && amin == 62 && amic == 2, "atk is not 2.62.2");
    CHECK(smaj == 2 && smin == 62 && smic == 2, "atspi is not 2.62.2");

    /* 2.62 names the push button role "button" (ARIA's name), in ATK and atspi alike. */
    const gchar *r = atk_role_get_name(ATK_ROLE_PUSH_BUTTON);
    CHECK(r && strcmp(r, "button") == 0, "atk_role_get_name(PUSH_BUTTON) = %s", r ? r : "(null)");
    CHECK(r && atk_role_for_name(r) == ATK_ROLE_PUSH_BUTTON, "atk_role_for_name(%s)", r ? r : "(null)");
    CHECK(atk_role_for_name("no such role") == ATK_ROLE_INVALID, "atk_role_for_name(no such role)");
    const gchar *st = atk_state_type_get_name(ATK_STATE_FOCUSED);
    CHECK(st && strcmp(st, "focused") == 0, "atk_state_type_get_name(FOCUSED) = %s", st ? st : "(null)");
    CHECK(atk_state_type_for_name("focused") == ATK_STATE_FOCUSED, "atk_state_type_for_name(focused)");

    AtkStateSet *set = atk_state_set_new();
    atk_state_set_add_state(set, ATK_STATE_VISIBLE);
    CHECK(atk_state_set_contains_state(set, ATK_STATE_VISIBLE)
          && !atk_state_set_contains_state(set, ATK_STATE_FOCUSED), "AtkStateSet");
    g_object_unref(set);

    gchar *sr = atspi_role_get_name(ATSPI_ROLE_PUSH_BUTTON);
    CHECK(sr && strcmp(sr, "button") == 0, "atspi_role_get_name(PUSH_BUTTON) = %s", sr ? sr : "(null)");
    g_free(sr);

    /* atk-bridge's entry points resolve (calling init would look for a session bus). */
    int (*init)(int *, char ***) = atk_bridge_adaptor_init;
    void (*cleanup)(void) = atk_bridge_adaptor_cleanup;
    CHECK(init != NULL && cleanup != NULL, "atk-bridge entry points");

    if (failures) { fprintf(stderr, "%d check(s) failed\n", failures); return 1; }
    puts("ATK and atspi versions, role and state names, atk-bridge entry points pass");
    return 0;
}
C

mkdir -p "${M}/bin"
"${CC_BIN}" -O2 -Wall -Werror "${cflags[@]}" "${T}/check.c" -o "${M}/bin/a11y-check" \
    -Wl,--no-as-needed "${libs[@]}" -Wl,-rpath,'$ORIGIN/../lib' \
    ${CVC_DEPS_PREFIX:+"-Wl,-rpath,${CVC_DEPS_PREFIX}/lib"} \
    || fail "the consumer does not build against the copy's libraries"
ok "a consumer builds against the copy's headers and libraries"

mv "${M}" "${T}/moved"
M="${T}/moved"
out="$(env -u LD_LIBRARY_PATH -u LD_PRELOAD -u DBUS_SESSION_BUS_ADDRESS -u DISPLAY \
        "${M}/bin/a11y-check" 2>&1)" \
    || fail "the consumer, from the moved copy:"$'\n'"${out}"
ok "${out//$'\n'/; }"

loaded="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/a11y-check")"
if grep -q 'not found' <<<"${loaded}"; then
    fail "unresolved libraries:"$'\n'"$(grep 'not found' <<<"${loaded}")"
fi
for l in libatk-1.0.so.0 libatspi.so.0 libatk-bridge-2.0.so.0; do
    resolved="$(sed -n "s/^[[:space:]]*${l//./\\.} => \\([^ ]*\\).*/\\1/p" <<<"${loaded}")"
    [[ -n "${resolved}" ]] || fail "the consumer does not load ${l}"
    [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "$(cd "${M}/lib" && pwd -P)" ]] \
        || fail "the consumer loads ${l} from '${resolved}', not the moved prefix"
done
ok "the consumer loads libatk-1.0, libatspi and libatk-bridge-2.0 from the moved prefix"

allowed_common=" libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 libglib-2.0.so.0 libgobject-2.0.so.0 "
for l in libatk-1.0.so.0 libatspi.so.0 libatk-bridge-2.0.so.0; do
    case "${l}" in
        libatk-1.0.so.0)        allowed="${allowed_common}" ;;
        libatspi.so.0)          allowed="${allowed_common} libgio-2.0.so.0 libdbus-1.so.3 libX11.so.6 libXi.so.6 libXtst.so.6 " ;;
        libatk-bridge-2.0.so.0) allowed="${allowed_common} libgio-2.0.so.0 libgmodule-2.0.so.0 libdbus-1.so.3 libatk-1.0.so.0 libatspi.so.0 " ;;
    esac
    dyn="$(readelf -d "$(readlink -f "${M}/lib/${l}")")"
    soname="$(sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    [[ "${soname}" == "${l}" ]] || fail "${l} has SONAME '${soname}'"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        # The dynamic loader is NEEDED on aarch64 (ld-linux-aarch64.so.1).
        case "${n}" in ld-linux*.so.*) continue ;; esac
        case "${allowed}" in *" ${n} "*) ;; *) fail "${l} needs ${n}" ;; esac
    done
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] || fail "${l} has the RUNPATH entry '${e}'"
    done
    ok "${l} needs ${needed//$'\n'/ }; RUNPATH '${rpath}'"
done

echo "-- at-spi2-core test passed --"
