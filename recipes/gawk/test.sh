#!/usr/bin/env bash
# recipes/gawk/test.sh — run gawk from a copy of the prefix moved somewhere
# else: it is 5.4.2 without MPFR or persistent memory; real programs give the
# expected output (fields, arrays, sorting, regex captures, gensub, printf,
# CSV input, time formatting, pipes, a two-way coprocess, getline, exit
# codes); the default AWKPATH and AWKLIBPATH are the moved copy's share/awk
# and lib/gawk, and gawk -i inplace, @include and @load find their files there
# and only there; AWKPATH/AWKLIBPATH still override; and the binaries need only
# the OS's libraries.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
echo "-- gawk test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for f in bin/gawk share/awk/inplace.awk share/awk/getopt.awk share/awk/join.awk \
         lib/gawk/inplace.so lib/gawk/filefuncs.so lib/gawk/readdir.so lib/gawk/time.so \
         lib/gawk/rwarray.so lib/gawk/ordchr.so; do
    test -e "${P}/${f}" || fail "${f} missing"
done
if [[ ! -L "${P}/bin/awk" || "$(readlink "${P}/bin/awk")" != gawk ]]; then
    fail "bin/awk is not a symlink to gawk"
fi
ok "bin/gawk, bin/awk, share/awk and lib/gawk present"

# Everything below runs a copy of the prefix at another path, with the
# environment's AWKPATH/AWKLIBPATH removed, so nothing can come from the
# directory the package was built in.  Checks read here-strings: with
# pipefail, `echo "$big" | grep -q` fails when grep stops early.
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/moved"
cp -Rp "${P}/." "${T}/moved/"
M="${T}/moved"
run() { (cd "${T}" && env -u AWKPATH -u AWKLIBPATH -u LD_LIBRARY_PATH LC_ALL=C TZ=UTC "$@"); }
gawk_() { run "${M}/bin/gawk" "$@"; }
expect() {  # expect NAME EXPECTED ACTUAL
    [[ "$3" == "$2" ]] || fail "$1: expected
$2
got
$3"
}

v="$(gawk_ --version 2>&1)" || fail "gawk --version: ${v}"
echo "    ${v%%$'\n'*}"
grep -q '^GNU Awk 5\.4\.2' <<<"${v}" || fail "gawk --version does not report GNU Awk 5.4.2"
if grep -q -E 'MPFR|GMP|PMA' <<<"${v%%$'\n'*}"; then
    fail "gawk was built with MPFR or persistent memory: ${v%%$'\n'*}"
fi
v="$(run "${M}/bin/awk" --version 2>&1)" || fail "awk --version: ${v}"
grep -q '^GNU Awk 5\.4\.2' <<<"${v}" || fail "bin/awk is not gawk 5.4.2"
ok "gawk and awk are GNU Awk 5.4.2, without MPFR or PMA"

# A program over a small table: field splitting, associative arrays, sorted
# traversal, printf, regex match with captures, gensub, split, toupper,
# integer and floating arithmetic, NR/NF/FILENAME.
cat > "${T}/hosts.txt" <<'EOF'
# name      role    vlan  addr
spine1      spine   10    10.0.0.1/31
leaf1       leaf    20    10.0.1.1/24
leaf2       leaf    20    10.0.2.1/24
border1     border  30    192.0.2.1/30
EOF
cat > "${T}/report.awk" <<'EOF'
/^#/ { next }
{
    n[$2]++
    vlans[$2] = vlans[$2] (vlans[$2] == "" ? "" : ",") $3
    if (match($4, /^([0-9]+)\.([0-9]+)\.([0-9]+)\.([0-9]+)\/([0-9]+)$/, m))
        hostbits += 32 - m[5]
    split($1, parts, /[0-9]+$/)
    up[$1] = toupper(parts[1]) gensub(/^[a-z]+([0-9]+)$/, "#\\1", 1, $1)
}
END {
    PROCINFO["sorted_in"] = "@ind_str_asc"
    for (r in n)
        printf "%-6s %d %s\n", r, n[r], vlans[r]
    PROCINFO["sorted_in"] = "@ind_str_desc"
    for (h in up)
        line = line (line == "" ? "" : " ") up[h]
    print line
    printf "rows=%d hostbits=%d mean=%.2f last=%s\n", NR - 1, hostbits, hostbits / (NR - 1), FILENAME
}
EOF
out="$(gawk_ -f report.awk hosts.txt)" || fail "report.awk: ${out}"
expect "report.awk" "border 1 30
leaf   2 20,20
spine  1 10
SPINE#1 LEAF#2 LEAF#1 BORDER#1
rows=4 hostbits=19 mean=4.75 last=hosts.txt" "${out}"
ok "a report program: fields, arrays, sorted_in, printf, match captures, gensub"

# CSV input (--csv, new in 5.3), strftime at a fixed time, bit operations,
# sprintf rounding, substr/index/length, string-to-number conversion.
printf 'name,comment\nleaf1,"has, a comma"\nleaf2,"quoted ""word"""\n' > "${T}/in.csv"
out="$(gawk_ --csv 'NR > 1 { print NF ":" $2 }' in.csv)" || fail "--csv: ${out}"
expect "--csv" '2:has, a comma
2:quoted "word"' "${out}"
out="$(gawk_ 'BEGIN {
    print strftime("%Y-%m-%d %H:%M:%S", 1700000000, 1)
    print and(0xF0, 0x3C), or(1, 6), xor(5, 3), lshift(1, 10), rshift(1024, 3)
    printf "%.3f %5.1e %x %o %c\n", 3.14159, 12345.678, 255, 8, 65
    s = "relocatable"; print length(s), substr(s, 3, 4), index(s, "cat"), s + 0, "42abc" + 1
}')" || fail "BEGIN builtins: ${out}"
expect "builtins" "2023-11-14 22:13:20
48 7 6 1024 128
3.142 1.2e+04 ff 10 A
11 loca 5 0 43" "${out}"
ok "--csv, strftime, bit functions, printf formats, string functions"

# Pipes: output to a command, getline from a command, a two-way coprocess,
# system()'s status and exit codes.
out="$(gawk_ 'BEGIN {
    print "c\nb\na" | "sort"; close("sort")
    while (("printf \"x y\\nz w\\n\"" | getline line) > 0) n++
    print "lines", n
    cmd = "sort -r"
    print "1\n3\n2" |& cmd; close(cmd, "to")
    while ((cmd |& getline l) > 0) printf "%s", l; print ""
    close(cmd)
    print "status", system("exit 3")
}')" || fail "pipes: ${out}"
expect "pipes" "a
b
c
lines 2
321
status 3" "${out}"
gawk_ 'BEGIN { exit 7 }' && fail "exit 7 returned 0" || rc=$?
[[ "${rc}" == 7 ]] || fail "exit 7 returned ${rc}"
ok "output and input pipes, a |& coprocess, system() and exit status"

# The default search paths are the moved copy's.
out="$(gawk_ 'BEGIN { print ENVIRON["AWKPATH"]; print ENVIRON["AWKLIBPATH"] }')" \
    || fail "ENVIRON: ${out}"
expect "default AWKPATH/AWKLIBPATH" ".:${M}/share/awk
${M}/lib/gawk" "${out}"
ok "default AWKPATH is .:<moved>/share/awk, AWKLIBPATH <moved>/lib/gawk"

# -i inplace (share/awk/inplace.awk loading lib/gawk/inplace.so), an @include
# of a library file, and extensions loaded with -l and @load.
printf 'leaf1 20\nleaf2 20\n' > "${T}/edit.txt"
gawk_ -i inplace '{ $2 = $2 + 100; print }' edit.txt || fail "gawk -i inplace failed"
expect "-i inplace" "leaf1 120
leaf2 120" "$(cat "${T}/edit.txt")"
out="$(gawk_ '@include "join"
BEGIN { n = split("a b c", a); print join(a, 1, n, "-") }')" || fail "@include join: ${out}"
expect "@include join" "a-b-c" "${out}"
out="$(gawk_ '@include "getopt"
BEGIN { while ((c = getopt(ARGC, ARGV, "ab:")) != -1) out = out (out == "" ? "" : " ") c "=" Optarg; print out; ARGC = 1 }' \
    -a -b val)" || fail "@include getopt: ${out}"
expect "@include getopt" "a= b=val" "${out}"
mkdir -p "${T}/dir"; : > "${T}/dir/f1"; : > "${T}/dir/f2"
out="$(gawk_ -l filefuncs -l readdir -l ordchr -l time -l rwarray 'BEGIN {
    stat("dir/f1", st); print st["type"], st["size"]
    while ((getline line < "dir") > 0) { split(line, f, "/"); if (f[2] !~ /^\./) names[f[2]] = 1 }
    PROCINFO["sorted_in"] = "@ind_str_asc"; for (k in names) s = s (s == "" ? "" : " ") k; print s
    print ord("A"), chr(66)
    print (gettimeofday() > 1700000000) ? "time ok" : "time bad"
    x["k"] = "v"; x["n"] = 3
    if (! writea("arr.bin", x)) print "writea failed"
    delete x
    if (! reada("arr.bin", x)) print "reada failed"
    print x["k"], x["n"] + 1
}')" || fail "extensions: ${out}"
expect "extensions" "file 0
f1 f2
65 B
time ok
v 4" "${out}"
ok "-i inplace, @include join/getopt, and filefuncs, readdir, ordchr, time, rwarray"

# ... found there and only there: with the moved copy's files gone they fail,
# although the build prefix still has them.
mv "${M}/share/awk/inplace.awk" "${T}/inplace.awk.saved"
if gawk_ -i inplace '{ print }' edit.txt >/dev/null 2>&1; then
    fail "gawk -i inplace found an inplace.awk other than the moved prefix's"
fi
mv "${T}/inplace.awk.saved" "${M}/share/awk/inplace.awk"
mv "${M}/lib/gawk/filefuncs.so" "${T}/filefuncs.so.saved"
if gawk_ -l filefuncs 'BEGIN { stat(".", s) }' >/dev/null 2>&1; then
    fail "@load filefuncs found a filefuncs.so other than the moved prefix's"
fi
mv "${T}/filefuncs.so.saved" "${M}/lib/gawk/filefuncs.so"
ok "share/awk and lib/gawk are read from the moved prefix only"

# A symlink to the binary elsewhere (e.g. /usr/local/bin/awk) still finds them.
mkdir -p "${T}/elsewhere"
ln -s "${M}/bin/gawk" "${T}/elsewhere/awk"
out="$(run "${T}/elsewhere/awk" 'BEGIN { print ENVIRON["AWKLIBPATH"] }')" || fail "symlinked awk: ${out}"
expect "symlinked awk AWKLIBPATH" "${M}/lib/gawk" "${out}"
ok "a symlink to bin/gawk elsewhere resolves the prefix through it"

# AWKPATH and AWKLIBPATH in the environment still win.
mkdir -p "${T}/mylib"
printf 'function hello() { return "from mylib" }\n' > "${T}/mylib/hello.awk"
out="$(cd "${T}" && env -u LD_LIBRARY_PATH AWKPATH="${T}/mylib" "${M}/bin/gawk" \
    '@include "hello"
BEGIN { print hello(); print ENVIRON["AWKPATH"] }')" || fail "AWKPATH override: ${out}"
expect "AWKPATH override" "from mylib
${T}/mylib" "${out}"
if (cd "${T}" && env AWKLIBPATH="${T}/mylib" "${M}/bin/gawk" -l filefuncs 'BEGIN { }' >/dev/null 2>&1); then
    fail "AWKLIBPATH=${T}/mylib still found filefuncs"
fi
ok "AWKPATH and AWKLIBPATH from the environment override the defaults"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no ELF checks on ${CVC_PLATFORM}"; echo "-- gawk test passed --"; exit 0 ;;
esac

if command -v readelf >/dev/null 2>&1; then
    for b in "${M}/bin/gawk" "${M}"/lib/gawk/*.so; do
        dyn="$(readelf -d "${b}")"
        for n in $(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}"); do
            case "${n}" in
                ld-linux*.so.*|libc.so.*|libm.so.*) ;;
                *) fail "${b#"${M}/"} needs ${n}" ;;
            esac
        done
        rp="$(sed -n 's/.*(\(RPATH\|RUNPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
        for e in ${rp//:/ }; do
            case "${e}" in
                '$ORIGIN'|'$ORIGIN/'*) ;;
                *) fail "${b#"${M}/"} has RUNPATH entry ${e}" ;;
            esac
        done
    done
    ok "bin/gawk and the extensions need only libc and libm, with no RUNPATH outside \$ORIGIN"
fi

echo "-- gawk test passed --"
