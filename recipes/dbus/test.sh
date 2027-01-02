#!/usr/bin/env bash
# recipes/dbus/test.sh — check the installed libdbus-1 from a copy of the prefix
# moved somewhere else, so nothing can come from where it was built:
#   - the headers (both include dirs), library, dbus-1.pc and DBus1 CMake files are
#     there, and dbus-1.pc is 1.16.6 and names no absolute install directory;
#   - a consumer built with the flags the copy's dbus-1.pc gives runs without a bus:
#     it marshals a method call carrying every basic type and a string array to
#     bytes, demarshals it and reads each argument back, checks the object path,
#     interface and bus name validators, and parses a D-Bus address;
#   - the library reports version 1.16.6;
#   - a shared bundle's consumer loads the moved copy's libdbus-1.so.3, which needs
#     only libc and has only $ORIGIN RUNPATH entries;
#   - the paths compiled into the library are the system's: the system bus at
#     /run/dbus/system_bus_socket and the machine-id at /var/lib/dbus/machine-id.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
VERSION=1.16.6
echo "-- dbus test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in include/dbus-1.0/dbus/dbus.h include/dbus-1.0/dbus/dbus-message.h \
         lib/dbus-1.0/include/dbus/dbus-arch-deps.h lib/pkgconfig/dbus-1.pc \
         lib/cmake/DBus1/DBus1Config.cmake lib/cmake/DBus1/DBus1ConfigVersion.cmake; do
    test -f "${P}/${f}" || fail "${f} missing"
done
if [[ -e "${P}/lib/libdbus-1.so.3" ]]; then
    link=shared
elif [[ -f "${P}/lib/libdbus-1.a" ]]; then
    link=static
else
    fail "neither lib/libdbus-1.so.3 nor lib/libdbus-1.a installed"
fi
grep -q "^Version: ${VERSION}\$" "${P}/lib/pkgconfig/dbus-1.pc" || fail "dbus-1.pc is not version ${VERSION}"
for f in lib/pkgconfig/dbus-1.pc lib/cmake/DBus1/DBus1Config.cmake; do
    if grep -q -F -- "${P}" "${P}/${f}"; then fail "${f} names the install directory ${P}"; fi
done
for d in bin libexec share/dbus-1; do
    [[ ! -e "${P}/${d}" ]] || fail "${d} installed (the library only is built)"
done
ok "headers, dbus-1.pc (${VERSION}), DBus1 CMake files and the ${link} library present; no daemon or tools"

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"

pc() { PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" PKG_CONFIG_PATH="" pkg-config "$@"; }
v="$(pc --modversion dbus-1)" || fail "pkg-config cannot read the copy's dbus-1.pc"
[[ "${v}" == "${VERSION}" ]] || fail "pkg-config says dbus-1 ${v}, not ${VERSION}"
_static=()
[[ "${link}" == static ]] && _static=(--static)
read -r -a cflags <<<"$(pc --cflags dbus-1)"
read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs dbus-1)"
for f in "${cflags[@]}"; do
    [[ "${f}" == -I* ]] || continue
    _d="$(cd "${f#-I}" && pwd -P)" || fail "dbus-1.pc's include directory '${f#-I}' does not exist"
    [[ "${_d}" == "$(cd "${M}" && pwd -P)"/* ]] || fail "dbus-1.pc's include directory '${f#-I}' is not in the copy"
done
ok "pkg-config reads the copy's dbus-1.pc: ${cflags[*]} ${libs[*]}"

cat > "${T}/check.c" <<'C'
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dbus/dbus.h>

static int failures;
#define CHECK(cond, ...) do { if (!(cond)) { fprintf(stderr, "  " __VA_ARGS__); fputc('\n', stderr); failures++; } } while (0)

int main(void)
{
    int major = 0, minor = 0, micro = 0;
    dbus_get_version(&major, &minor, &micro);
    printf("libdbus %d.%d.%d\n", major, minor, micro);
    CHECK(major == 1 && minor == 16 && micro == 6, "dbus_get_version: %d.%d.%d", major, minor, micro);

    DBusMessage *m = dbus_message_new_method_call("org.example.Test", "/org/example/Obj",
                                                  "org.example.Iface", "Frob");
    CHECK(m != NULL, "dbus_message_new_method_call failed");
    if (!m) return 1;

    unsigned char y = 0xa5; dbus_bool_t b = TRUE; dbus_int16_t n = -12345; dbus_uint16_t q = 54321;
    dbus_int32_t i = -123456789; dbus_uint32_t u = 4000000000u;
    dbus_int64_t x = -1234567890123LL; dbus_uint64_t t = 18000000000000000000ULL;
    double d = 3.25; const char *s = "h\xc3\xa9llo"; const char *o = "/a/b"; const char *g = "a{sv}";
    const char *strv[] = { "one", "two", "three" }; const char **sp = strv;
    CHECK(dbus_message_append_args(m,
            DBUS_TYPE_BYTE, &y, DBUS_TYPE_BOOLEAN, &b, DBUS_TYPE_INT16, &n, DBUS_TYPE_UINT16, &q,
            DBUS_TYPE_INT32, &i, DBUS_TYPE_UINT32, &u, DBUS_TYPE_INT64, &x, DBUS_TYPE_UINT64, &t,
            DBUS_TYPE_DOUBLE, &d, DBUS_TYPE_STRING, &s, DBUS_TYPE_OBJECT_PATH, &o,
            DBUS_TYPE_SIGNATURE, &g, DBUS_TYPE_ARRAY, DBUS_TYPE_STRING, &sp, 3,
            DBUS_TYPE_INVALID), "dbus_message_append_args failed");
    dbus_message_set_serial(m, 7);

    char *blob = NULL; int len = 0;
    CHECK(dbus_message_marshal(m, &blob, &len), "dbus_message_marshal failed");
    CHECK(dbus_message_demarshal_bytes_needed(blob, len) == len, "bytes_needed != %d", len);

    DBusError err; dbus_error_init(&err);
    DBusMessage *r = dbus_message_demarshal(blob, len, &err);
    CHECK(r != NULL, "dbus_message_demarshal: %s", err.message ? err.message : "?");
    if (!r) return 1;
    CHECK(strcmp(dbus_message_get_signature(r), "ybnqiuxtdsogas") == 0,
          "signature %s", dbus_message_get_signature(r));
    CHECK(strcmp(dbus_message_get_member(r), "Frob") == 0, "member");
    CHECK(strcmp(dbus_message_get_path(r), "/org/example/Obj") == 0, "path");
    CHECK(dbus_message_get_serial(r) == 7, "serial");

    unsigned char y2; dbus_bool_t b2; dbus_int16_t n2; dbus_uint16_t q2; dbus_int32_t i2; dbus_uint32_t u2;
    dbus_int64_t x2; dbus_uint64_t t2; double d2; const char *s2, *o2, *g2; char **sv = NULL; int svn = 0;
    CHECK(dbus_message_get_args(r, &err,
            DBUS_TYPE_BYTE, &y2, DBUS_TYPE_BOOLEAN, &b2, DBUS_TYPE_INT16, &n2, DBUS_TYPE_UINT16, &q2,
            DBUS_TYPE_INT32, &i2, DBUS_TYPE_UINT32, &u2, DBUS_TYPE_INT64, &x2, DBUS_TYPE_UINT64, &t2,
            DBUS_TYPE_DOUBLE, &d2, DBUS_TYPE_STRING, &s2, DBUS_TYPE_OBJECT_PATH, &o2,
            DBUS_TYPE_SIGNATURE, &g2, DBUS_TYPE_ARRAY, DBUS_TYPE_STRING, &sv, &svn,
            DBUS_TYPE_INVALID), "dbus_message_get_args: %s", err.message ? err.message : "?");
    CHECK(y2 == y && b2 == b && n2 == n && q2 == q && i2 == i && u2 == u && x2 == x && t2 == t && d2 == d,
          "a basic value changed in the round trip");
    CHECK(strcmp(s2, s) == 0 && strcmp(o2, o) == 0 && strcmp(g2, g) == 0, "a string changed in the round trip");
    CHECK(svn == 3 && sv && strcmp(sv[0], "one") == 0 && strcmp(sv[2], "three") == 0, "the string array changed");
    dbus_free_string_array(sv);

    /* The validators and a bad string: an invalid UTF-8 string is refused. */
    CHECK(dbus_validate_path("/org/example", NULL) && !dbus_validate_path("org/example", NULL), "path validator");
    CHECK(dbus_validate_interface("org.example.Iface", NULL) && !dbus_validate_interface("noDots", NULL),
          "interface validator");
    CHECK(dbus_validate_bus_name(":1.42", NULL) && !dbus_validate_bus_name("9bad.name", NULL), "bus name validator");
    CHECK(!dbus_validate_utf8("\xff\xfe", NULL), "UTF-8 validator accepted 0xff 0xfe");

    DBusAddressEntry **entries = NULL; int ne = 0;
    CHECK(dbus_parse_address("unix:path=/run/x,guid=0123456789abcdef0123456789abcdef;tcp:host=localhost,port=1",
                             &entries, &ne, &err), "dbus_parse_address: %s", err.message ? err.message : "?");
    CHECK(ne == 2 && strcmp(dbus_address_entry_get_method(entries[0]), "unix") == 0
          && strcmp(dbus_address_entry_get_value(entries[0], "path"), "/run/x") == 0
          && strcmp(dbus_address_entry_get_value(entries[1], "port"), "1") == 0, "parsed address");
    dbus_address_entries_free(entries);

    dbus_free(blob); dbus_message_unref(m); dbus_message_unref(r);
    if (failures) { fprintf(stderr, "%d check(s) failed\n", failures); return 1; }
    puts("marshal round trip, validators and address parsing pass");
    return 0;
}
C

mkdir -p "${M}/bin"
"${CC_BIN}" -O2 -Wall -Werror "${cflags[@]}" "${T}/check.c" -o "${M}/bin/dbus-check" \
    "${libs[@]}" -Wl,-rpath,'$ORIGIN/../lib' \
    || fail "the consumer does not build against the copy's libdbus-1"
ok "a consumer builds against the copy's headers and ${link} library"

mv "${M}" "${T}/moved"
M="${T}/moved"
out="$(env -u LD_LIBRARY_PATH -u LD_PRELOAD -u DBUS_SESSION_BUS_ADDRESS "${M}/bin/dbus-check" 2>&1)" \
    || fail "the consumer, from the moved copy:"$'\n'"${out}"
ok "${out//$'\n'/; }"

if [[ "${link}" == shared ]]; then
    lib="$(readlink -f "${M}/lib/libdbus-1.so.3")"
    resolved="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/dbus-check" \
        | sed -n 's/^[[:space:]]*libdbus-1\.so\.3 => \([^ ]*\).*/\1/p')"
    [[ -n "${resolved}" ]] || fail "the consumer does not load libdbus-1.so.3"
    [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "$(cd "${M}/lib" && pwd -P)" ]] \
        || fail "the consumer loads libdbus-1 from '${resolved}', not the moved prefix"
    ok "the consumer loads libdbus-1.so.3 from the moved prefix"

    dyn="$(readelf -d "${lib}")"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        case "${n}" in
            libc.so.6|ld-linux*.so.*) ;;
            *) fail "libdbus-1.so.3 needs ${n}" ;;
        esac
    done
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] || fail "libdbus-1.so.3 has the RUNPATH entry '${e}'"
    done
    ok "libdbus-1.so.3 needs ${needed//$'\n'/ }; RUNPATH '${rpath}'"
else
    lib="${M}/lib/libdbus-1.a"
fi
for s in 'unix:path=/run/dbus/system_bus_socket' '/var/lib/dbus/machine-id'; do
    grep -q -a -F -- "${s}" "${lib}" || fail "${lib##*/} does not contain '${s}'"
done
ok "compiled-in system paths: /run/dbus/system_bus_socket, /var/lib/dbus/machine-id"

echo "-- dbus test passed --"
