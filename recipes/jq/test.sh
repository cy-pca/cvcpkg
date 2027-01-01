#!/usr/bin/env bash
# recipes/jq/test.sh — run the installed jq from a copy of the prefix moved
# somewhere else, on JSON documents written here: filters, paths and updates,
# --arg/--argjson/--rawfile/--slurpfile, slurp/raw/stream input, the @ formats,
# dates, regular expressions (the compiled-in oniguruma) and the regex parse
# depth limit against GHSA-f946-j5j2-4w5m, arbitrary-precision literals
# (decNumber), exit codes, and jq's default module path, whose $ORIGIN is
# dirname(argv[0]): a module in the moved copy's lib/jq is found when jq is run
# by its path, not through a symlink elsewhere or through PATH.  Then the
# linkage: bin/jq loads the moved copy's libjq.so.1 through $ORIGIN/../lib and
# nothing else but the C library (Ubuntu's libjq1 is libjq.so.1 too, and the
# loader would otherwise take it), bin/jq carries no oniguruma of its own,
# libjq exports only its API, and a C program built against the moved prefix's
# jq.h/libjq.pc runs a jq program (regex included) through the library and
# gets the same depth limit.
# The jq programs are single-quoted on purpose: their $names are jq variables.
# shellcheck disable=SC2016
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- jq test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in bin/jq include/jq.h include/jv.h lib/pkgconfig/libjq.pc share/man/man1/jq.1; do
    test -e "${P}/${f}" || fail "${f} missing"
done
if [[ -e "${P}/lib/libjq.so.1" ]]; then
    LINK=shared
elif [[ -e "${P}/lib/libjq.a" ]]; then
    LINK=static
else
    fail "neither lib/libjq.so.1 nor lib/libjq.a is installed"
fi
for f in lib/libonig.so.5 lib/libonig.a include/oniguruma.h bin/onig-config lib/pkgconfig/oniguruma.pc; do
    test ! -e "${P}/${f}" || fail "${f} is installed: oniguruma belongs inside libjq"
done
grep -q '^\.TH "JQ" "1"' "${P}/share/man/man1/jq.1" || fail "share/man/man1/jq.1 is not jq's man page"
ok "bin/jq, libjq (${LINK}), jq.h, jv.h, libjq.pc and jq.1 present; no oniguruma files"

# Everything below runs from a copy of the prefix at another path, so nothing can
# come from the directory the package was built in.  Checks read their text from
# here-strings: with pipefail, `echo "$big" | grep -q` fails when grep stops early.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved" "${T}/home"
cp -Rp "${P}/." "${T}/moved/"
M="${T}/moved"
# HOME so no ~/.jq (file or module directory) is read; LC_ALL for strftime's %a.
run() { env -u LD_LIBRARY_PATH -u JQ_COLORS HOME="${T}/home" LC_ALL=C "${M}/bin/jq" "$@"; }
# expect DESCRIPTION EXPECTED JQ-ARGS...: jq's stdout must be EXPECTED exactly.
expect() {
    local what="$1" want="$2" got
    shift 2
    got="$(run "$@" 2>&1)" || fail "${what}: jq exited $?: ${got}"
    [[ "${got}" == "${want}" ]] || fail "${what}: got '${got}', want '${want}'"
}

v="$(run --version)"
[[ "${v}" == "jq-1.8.2" ]] || fail "jq --version printed '${v}', not jq-1.8.2"
c="$(run --build-configuration)"
echo "    ${c}"
grep -q -e '--with-oniguruma=builtin' <<<"${c}" || fail "--build-configuration does not list --with-oniguruma=builtin"
if grep -q -e '--prefix=' <<<"${c}"; then
    fail "--build-configuration names the build's --prefix"
fi
# Builtins live in libjq, and these are new in 1.8 (NEWS.md): a 1.7 libjq.so.1
# (Ubuntu 24.04's) loaded by mistake fails to compile any of them.
expect "jq 1.8 builtins" '["ab",true,[3],true,12]' -n -c \
    '[("xabx" | trimstr("x")), ("true" | toboolean), [skip(2; 1, 2, 3)], have_decnum, ([1,2,3] | add(.[] * 2))]'
ok "jq 1.8.2, with the builtin oniguruma and 1.8's builtins"

# A lab inventory.  Documentation addresses (RFC 5737) only.
cat > "${T}/lab.json" <<'JSON'
{
  "lab": "carp",
  "hosts": [
    {"name": "spine1", "role": "spine", "ifaces": [
      {"name": "eth0", "mtu": 9000, "addr": "192.0.2.1/24"},
      {"name": "eth1", "mtu": 1500, "addr": "198.51.100.1/25"}]},
    {"name": "leaf1", "role": "leaf", "ifaces": [
      {"name": "eth0", "mtu": 9000, "addr": "192.0.2.11/24"}]},
    {"name": "leaf2", "role": "leaf", "ifaces": []}
  ]
}
JSON
L="${T}/lab.json"
expect "select, -r" $'leaf1\nleaf2' -r '.hosts[] | select(.role == "leaf") | .name' "${L}"
expect "object construction, sort_by" '[{"name":"leaf2","n":0},{"name":"leaf1","n":1},{"name":"spine1","n":2}]' \
    -c '[.hosts[] | {name, n: (.ifaces | length)}] | sort_by(.n)' "${L}"
expect "group_by, reduce" '{"leaf":2,"spine":1}' \
    -c 'reduce (.hosts | group_by(.role)[]) as $g ({}; .[$g[0].role] = ($g | length))' "${L}"
expect "--arg, --argjson" '["spine1/eth0"]' -c --arg role spine --argjson min 2000 \
    '[.hosts[] | select(.role == $role) | .name as $h | .ifaces[] | select(.mtu >= $min) | "\($h)/\(.name)"]' "${L}"
expect "update-assignment, paths" '[9000,9000]' -c '.hosts[0].ifaces[1].mtu |= . + 7500 | [.hosts[0].ifaces[].mtu]' "${L}"
expect "del" '["spine1","leaf1"]' -c 'del(.hosts[] | select(.ifaces == [])) | [.hosts[].name]' "${L}"
expect "paths, getpath" '"198.51.100.1/25"' 'getpath(first(paths(type == "string" and startswith("198."))))' "${L}"
expect "-S, --tab" $'{\n\t"a": 1,\n\t"b": 2\n}' -S --tab . <<<'{"b":2,"a":1}'
ok "select, object construction, sort_by/group_by/reduce, --arg/--argjson, |=, del, paths, -S"

expect "@tsv" $'spine1\teth0\t9000\nspine1\teth1\t1500\nleaf1\teth0\t9000' \
    -r '.hosts[] | .name as $h | .ifaces[] | [$h, .name, .mtu] | @tsv' "${L}"
expect "@csv" '"spine1","leaf1","leaf2"' -r '[.hosts[].name] | @csv' "${L}"
expect "@sh" "'it'\\''s' 'a b'" -r -n '["it'\''s", "a b"] | @sh'
expect "@uri" 'a%20b%26c%2F%C3%A9' -r -n '"a b&c/é" | @uri'
expect "@base64, @base64d" '["amF5cQ==","jayq"]' -c -n '"jayq" | [@base64, (@base64 | @base64d)]'
expect "@html, @json" '["&lt;a&gt; &amp;","{\"a\":[1]}"]' -c -n '["<a> &" | @html, ({a:[1]} | @json)]'
expect "tojson, fromjson" 'true' -n '{"x": [1, "y", null]} as $v | ($v | tojson | fromjson) == $v'
ok "@tsv @csv @sh @uri @base64 @base64d @html @json, tojson/fromjson"

expect "--slurp" '6' -s 'add' <<<'1 2 3'
expect "-n, inputs" '3' -n '[inputs.x] | add' <<<$'{"x":1}\n{"x":2}'
expect "-R, split" $'["a","b"]\n["c","d"]' -R -c 'split(",")' <<<$'a,b\nc,d'
expect "--stream" $'[["a",0],1]\n[["a",1,"b"],2]\n[["a",1,"b"]]\n[["a",1]]\n[["a"]]' -c --stream . <<<'{"a":[1,{"b":2}]}'
expect "tostream, fromstream" 'true' -c '. as $d | [tostream] | fromstream(.[]) == $d' "${L}"
printf 'line one\nline two\n' > "${T}/notes.txt"
expect "--rawfile" '["line one","line two",""]' -c -n --rawfile t "${T}/notes.txt" '$t | split("\n")'
expect "--slurpfile" '3' -n --slurpfile d "${L}" '$d[0].hosts | length'
expect "input_filename" '"lab.json"' 'input_filename | split("/") | last' "${L}"
v="$(env -u LD_LIBRARY_PATH HOME="${T}/home" CVC_JQ_TEST=ok "${M}/bin/jq" -n -r '$ENV.CVC_JQ_TEST + "/" + env.CVC_JQ_TEST')"
[[ "${v}" == "ok/ok" ]] || fail "\$ENV/env: got '${v}'"
ok "--slurp, -n/inputs, -R, --stream/fromstream, --rawfile, --slurpfile, input_filename, \$ENV"

expect "fromdateiso8601" '1798761599' -n '"2026-12-31T23:59:59Z" | fromdateiso8601'
expect "todate, strftime" '["2026-12-31T23:59:59Z","2026-12-31 23:59 Thu"]' -c -n \
    '1798761599 | [todate, strftime("%Y-%m-%d %H:%M %a")]'
expect "strptime, mktime" '1798761599' -n '"31 Dec 2026 23:59:59" | strptime("%d %b %Y %H:%M:%S") | mktime'
expect "math" '[1024,2,1,1,3]' -c -n '[pow(2; 10), (100 | log10), (1.5 | floor), (7 % 3), (27 | cbrt | round)]'
expect "large array" '39999800000' -n '[range(200000)] | map(. * 2) | add'
expect "deep nesting" '6001' -n 'reduce range(3000) as $i (0; [.]) | tojson | length'
ok "dates (iso8601, strftime, strptime/mktime), math, a 200000-element array, 3000-deep nesting"

# Regular expressions come from the oniguruma compiled into libjq (or bin/jq).
expect "capture" '[24,25,24]' -c '[.hosts[].ifaces[].addr | capture("^(?<ip>[0-9.]+)/(?<len>[0-9]+)$").len | tonumber]' "${L}"
expect "test, flags" '[true,false,true]' -c -n '["Spine1", "leaf9", "SPINE2"] | map(test("^spine[0-9]$"; "i") and (test("9") | not))'
expect "match offsets" '[[0,3],[9,3]]' -c -n '"eth0 and eth1" | [match("eth"; "g") | [.offset, .length]]'
expect "scan" '["192","0","2","1"]' -c -n '"192.0.2.1" | [scan("[0-9]+")]'
expect "sub, gsub with named captures" '"eth-0 / eth-1"' -n '"eth0 / eth1" | gsub("(?<n>[a-z]+)(?<d>[0-9])"; "\(.n)-\(.d)")'
expect "splits" '["a","b","c"]' -c -n '["a, b,c" | splits(", *")]'
expect "unicode properties" '[true,false,true]' -c -n '["über", "Über"] | [(.[0] | test("^\\p{Ll}+$")), (.[1] | test("^\\p{Ll}")), (.[1] | test("^\\p{Lu}\\p{Ll}+$"))]'
e="$(run -n '"a" | test("(")' 2>&1)" && fail "an invalid regex compiled: ${e}"
grep -q 'unmatched parenthesis' <<<"${e}" || fail "an invalid regex gave '${e}', not oniguruma's error"
ok "capture, test with flags, match, scan, sub/gsub, splits, \\p{Ll}, oniguruma's errors"

# GHSA-f946-j5j2-4w5m: oniguruma's parser recurses once per nesting level, and
# jq lowers its parse depth limit from 4096 to 1024 (in jq_init(), by
# regex-depth-limit-in-libjq.patch, so it reaches the oniguruma libjq uses), so
# a deep regex is refused before the parser runs out of stack.  N nested groups
# count about 2N: 500 parse, 600 must be refused (with the default limit they
# parse up to 2047).  Then with a 1 MB stack, where 2000 nested groups crash a jq
# whose regex engine kept the default limit (SIGSEGV), they must be refused too.
nested='("(" * $n) + "a" + (")" * $n) as $re | "a" | test($re)'
expect "a regex of 500 nested groups" 'true' -n --argjson n 500 "${nested}"
rc=0; e="$(run -n --argjson n 600 "${nested}" 2>&1)" || rc=$?
if [[ "${rc}" != 5 ]] || ! grep -q 'Regex failure: parse depth limit over' <<<"${e}"; then
    fail "a regex of 600 nested groups exited ${rc} with '${e}', not 5 with oniguruma's parse depth limit: the 1024 limit does not reach the regex engine"
fi
rc=0; e="$(ulimit -c 0; ulimit -S -s 1024 && run -n --argjson n 2000 "${nested}" 2>&1)" || rc=$?
if [[ "${rc}" != 5 ]] || ! grep -q 'Regex failure: parse depth limit over' <<<"${e}"; then
    fail "a regex of 2000 nested groups under a 1 MB stack exited ${rc} with '${e}', not 5 with the parse depth limit"
fi
ok "regex parse depth limit: 500 nested groups parse, 600 and (with a 1 MB stack) 2000 are refused, not a crash"

# decNumber keeps a literal's digits while nothing computes with it.
expect "decNumber literal" '100000000000000000000000000001' . <<<'100000000000000000000000000001'
expect "decNumber comparison" 'true' -n '100000000000000000000000000001 > 100000000000000000000000000000'
ok "arbitrary-precision literals (decNumber)"

rc=0; run -e '.lab == "lab"' "${L}" >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 1 ]] || fail "-e with a false result exited ${rc}, not 1"
rc=0; run -e 'empty' "${L}" >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 4 ]] || fail "-e with no output exited ${rc}, not 4"
rc=0; run --no-such-option . "${L}" >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 2 ]] || fail "an unknown option exited ${rc}, not 2"
rc=0; e="$(run . 2>&1 <<<'{"a":')" || rc=$?
if [[ "${rc}" != 5 ]] || ! grep -q 'parse error: Unfinished JSON term' <<<"${e}"; then
    fail "truncated JSON exited ${rc} with '${e}', not 5 with a parse error"
fi
rc=0; run -n '.[' >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 3 ]] || fail "a compile error exited ${rc}, not 3"
rc=0; run -n 'error("boom")' >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 5 ]] || fail "error() exited ${rc}, not 5"
rc=0; run -n '"bye\n" | halt_error(7)' >/dev/null 2>&1 || rc=$?
[[ "${rc}" == 7 ]] || fail "halt_error(7) exited ${rc}"
ok "exit codes: -e false 1, -e empty 4, bad option 2, truncated JSON 5, compile error 3, error() 5, halt_error(7) 7"

# jq's default module path is ~/.jq, $ORIGIN/../lib/jq and $ORIGIN/../lib, and its
# $ORIGIN is dirname(argv[0]) (src/main.c), not the executable's directory.  Run by
# its path, the moved copy finds a module in its own lib/jq.  Run through a symlink
# in another directory, $ORIGIN is the symlink's directory (the loader still finds
# the moved libjq.so.1: its $ORIGIN is the executable's).  Run through PATH, argv[0]
# is "jq", $ORIGIN is ".", and the search is ./../lib/jq from the current
# directory: the prefix's module is not found, and one in the current directory's
# ../lib/jq is.  -L adds a directory, whichever way jq is run.
mkdir -p "${M}/lib/jq" "${T}/mods" "${T}/links/bin" "${T}/elsewhere/lib/jq" "${T}/elsewhere/work"
echo 'def twice: . * 2;' > "${M}/lib/jq/cvclab.jq"
echo 'def twice: . * 3;' > "${T}/elsewhere/lib/jq/cvclab.jq"
echo 'def leafs: [.hosts[] | select(.role == "leaf") | .name];' > "${T}/mods/inv.jq"
ln -s "${M}/bin/jq" "${T}/links/bin/jq"
imp='import "cvclab" as c; 21 | c::twice'
expect "module via \$ORIGIN/../lib/jq, jq run by its path" '42' -n "${imp}"
expect "module via -L" '["leaf1","leaf2"]' -c -L "${T}/mods" 'include "inv"; leafs' "${L}"
# via_path DIR ARGS...: run the moved jq as plain "jq", found through PATH, from DIR.
via_path() {
    local dir="$1"
    shift
    (cd "${dir}" && env -u LD_LIBRARY_PATH -u JQ_COLORS HOME="${T}/home" LC_ALL=C PATH="${M}/bin:${PATH}" jq "$@")
}
v="$(env -u LD_LIBRARY_PATH HOME="${T}/home" "${T}/links/bin/jq" -n -c '[("xabx" | trimstr("x")), have_decnum]' 2>&1)" \
    || fail "jq run through a symlink exited $?: ${v}"
[[ "${v}" == '["ab",true]' ]] || fail "jq run through a symlink printed '${v}': not the moved 1.8.2 libjq"
rc=0; e="$(cd "${T}/home" && env -u LD_LIBRARY_PATH HOME="${T}/home" "${T}/links/bin/jq" -n "${imp}" 2>&1)" || rc=$?
if [[ "${rc}" == 0 ]] || ! grep -q 'module not found: cvclab' <<<"${e}"; then
    fail "jq run through a symlink in another directory gave '${e}' (exit ${rc}), not 'module not found': is \$ORIGIN no longer dirname(argv[0])?"
fi
v="$(via_path "${T}" --version)"
[[ "${v}" == "jq-1.8.2" ]] || fail "jq found through PATH printed '${v}'"
rc=0; e="$(via_path "${T}/home" -n "${imp}" 2>&1)" || rc=$?
if [[ "${rc}" == 0 ]] || ! grep -q 'module not found: cvclab' <<<"${e}"; then
    fail "jq found through PATH, run from another directory, gave '${e}' (exit ${rc}), not 'module not found'"
fi
e="$(via_path "${T}/elsewhere/work" -n "${imp}" 2>&1)" || fail "jq found through PATH did not load ../lib/jq/cvclab.jq from the current directory: ${e}"
[[ "${e}" == 63 ]] || fail "jq found through PATH loaded a module that printed '${e}', not the current directory's ../lib/jq/cvclab.jq (63)"
e="$(via_path "${T}/home" -c -L "${T}/mods" 'include "inv"; leafs' "${L}" 2>&1)" || fail "-L with jq found through PATH: ${e}"
[[ "${e}" == '["leaf1","leaf2"]' ]] || fail "-L with jq found through PATH printed '${e}'"
rm -rf "${M}/lib/jq" "${T}/links" "${T}/elsewhere"
ok "module path: \$ORIGIN is dirname(argv[0]): found by path; through a symlink or PATH, not the prefix's lib/jq; -L always"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no ELF checks on ${CVC_PLATFORM}"; echo "-- jq test passed --"; exit 0 ;;
esac

needed() { sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"$(readelf -d "$1")" | sort; }
runpath() { sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"$(readelf -d "$1")"; }
os_lib() {
    case "$1" in
        ld-linux*.so.*|libc.so.*|libm.so.*) return 0 ;;
    esac
    return 1
}
for n in $(needed "${M}/bin/jq"); do
    os_lib "${n}" || [[ "${LINK}" == shared && "${n}" == libjq.so.1 ]] || fail "bin/jq needs ${n}"
done
if [[ "${LINK}" == shared ]]; then
    grep -q '^libjq\.so\.1$' <<<"$(needed "${M}/bin/jq")" || fail "bin/jq does not link libjq.so.1"
    rp="$(runpath "${M}/bin/jq")"
    [[ ":${rp}:" == *':$ORIGIN/../lib:'* ]] || fail "bin/jq's RUNPATH '${rp}' has no \$ORIGIN/../lib"
    for so in "${M}/bin/jq" "${M}"/lib/libjq.so.1; do
        IFS=: read -r -a entries <<<"$(runpath "${so}")"
        for e in ${entries[@]+"${entries[@]}"}; do
            [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] \
                || fail "${so#"${M}"/} has the RUNPATH entry '${e}'"
        done
    done
    for n in $(needed "${M}/lib/libjq.so.1"); do
        os_lib "${n}" || fail "lib/libjq.so.1 needs ${n}"
    done
    resolved="$(sed -n 's/^[[:space:]]*libjq\.so\.1 => \([^ ]*\).*/\1/p' <<<"$(env -u LD_LIBRARY_PATH ldd "${M}/bin/jq")")"
    [[ -n "${resolved}" && "$(realpath -e "${resolved}")" == "$(realpath -e "${M}/lib/libjq.so.1")" ]] \
        || fail "the moved bin/jq loads libjq.so.1 from '${resolved}', not ${M}/lib"
    exports="$(nm -D --defined-only "${M}/lib/libjq.so.1" | awk 'NF >= 3 { print $3 }')"
    bad="$(grep -v -E '^(jq|jv)_' <<<"${exports}" || true)"
    [[ -z "${bad}" ]] || fail "lib/libjq.so.1 exports more than jq_*/jv_*: ${bad//$'\n'/ }"
    # One oniguruma in the process: libjq.so.1's.  A copy in bin/jq (upstream's
    # main() pulled one in for onig_set_parse_depth_limit) is where the depth
    # limit would go instead.  Skipped when bin/jq has no symbol table (stripped).
    syms="$(nm --defined-only "${M}/bin/jq" 2>/dev/null || true)"
    if [[ -n "${syms}" ]]; then
        onig="$(grep -i -E ' [a-z] (onig|ParseDepthLimit)' <<<"${syms}" || true)"
        [[ -z "${onig}" ]] || fail "bin/jq carries its own oniguruma ($(wc -l <<<"${onig}") symbols, e.g. $(head -1 <<<"${onig}"))"
        what="no oniguruma in bin/jq"
    else
        what="bin/jq has no symbol table to check for oniguruma"
    fi
    ok "bin/jq loads the moved lib/libjq.so.1 via \$ORIGIN/../lib; ${what}; libjq.so.1 needs only libc/libm and exports only jq_*/jv_*"
else
    ok "bin/jq (static libjq) needs only libc/libm"
fi

# A C program built against the moved prefix runs a jq program through libjq.
CC_BIN="${CC:-cc}"
if ! command -v "${CC_BIN}" >/dev/null 2>&1; then
    ok "no C compiler; libjq's C API not exercised"
else
    cat > "${T}/libjq_test.c" <<'C'
#include <stdio.h>
#include <string.h>
#include <jq.h>
#include <jv.h>

int main(void) {
    jq_state *jq = jq_init();
    if (jq == NULL)
        return 2;
    if (!jq_compile(jq, "[.hosts[] | select(.name | test(\"^leaf[0-9]+$\")) | .name] | join(\",\")"))
        return 3;
    jv input = jv_parse("{\"hosts\":[{\"name\":\"spine1\"},{\"name\":\"leaf1\"},{\"name\":\"leaf22\"}]}");
    if (!jv_is_valid(input))
        return 4;
    jq_start(jq, input, 0);
    jv out = jq_next(jq);
    if (jv_get_kind(out) != JV_KIND_STRING)
        return 5;
    printf("%s\n", jv_string_value(out));
    jv_free(out);
    jq_teardown(&jq);

    /* The regex parse depth limit (GHSA-f946-j5j2-4w5m) is set by jq_init(), so
     * it holds for libjq's C API users too: 600 nested groups are refused. */
    jq = jq_init();
    if (jq == NULL)
        return 6;
    if (!jq_compile(jq, "(\"(\" * 600) + \"a\" + (\")\" * 600) as $re | \"a\" | test($re)"))
        return 7;
    jq_start(jq, jv_null(), 0);
    out = jq_next(jq);
    if (jv_is_valid(out))
        return 8;
    jv msg = jv_invalid_get_msg(out);
    if (jv_get_kind(msg) != JV_KIND_STRING || strstr(jv_string_value(msg), "parse depth limit over") == NULL)
        return 9;
    jv_free(msg);
    jq_teardown(&jq);
    return 0;
}
C
    if command -v pkg-config >/dev/null 2>&1; then
        read -r -a cflags <<<"$(PKG_CONFIG_PATH="${M}/lib/pkgconfig" PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" pkg-config --cflags libjq)"
        read -r -a libs <<<"$(PKG_CONFIG_PATH="${M}/lib/pkgconfig" PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" pkg-config --libs libjq)"
        pcdir="$(PKG_CONFIG_PATH="${M}/lib/pkgconfig" PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" pkg-config --variable=libdir libjq)"
        [[ "$(realpath -e "${pcdir}")" == "$(realpath -e "${M}/lib")" ]] \
            || fail "libjq.pc's libdir '${pcdir}' is not the moved prefix's lib/"
    else
        cflags=("-I${M}/include") libs=("-L${M}/lib" -ljq)
    fi
    extra=(-lm)
    [[ "${LINK}" == shared ]] && extra+=("-Wl,-rpath,${M}/lib")
    "${CC_BIN}" -o "${T}/libjq_test" "${T}/libjq_test.c" ${cflags[@]+"${cflags[@]}"} "${libs[@]}" "${extra[@]}" \
        || fail "a C program does not build against the moved prefix's libjq"
    out="$(env -u LD_LIBRARY_PATH "${T}/libjq_test")" || fail "the libjq C program exited $?"
    [[ "${out}" == "leaf1,leaf22" ]] || fail "the libjq C program printed '${out}'"
    ok "a C program built with the moved libjq.pc/jq.h runs a regex filter through libjq (${LINK}) and gets the regex depth limit"
fi

echo "-- jq test passed --"
