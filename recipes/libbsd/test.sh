#!/usr/bin/env bash
# recipes/libbsd/test.sh — check the installed libbsd by building consumers against
# it, from a copy of the prefix (with the libmd it depends on), and running them
# after that copy has moved again.
#
# The consumers are compiled with the flags the copy's libbsd.pc, libbsd-overlay.pc
# and libbsd-ctor.pc give (pkg-config, a build dependency, so it is on PATH here),
# linked with the RUNPATH $ORIGIN/../lib a relocatable tool in the prefix would
# have, and placed in the copy's bin/.  The copy is then moved, so the runs find
# libbsd and libmd only through that $ORIGIN.  They check:
#   - <bsd/...> (libbsd.pc): strlcpy/strlcat/strnstr, strtonum, strtoi/strtou,
#     humanize_number, dehumanize_number and expand_number, strmode and
#     setmode/getmode, strvis/strvisx/strunvis (a round trip of all 256 bytes),
#     fmtcheck, getbsize, reallocarray/recallocarray, arc4random, fgetln and
#     fparseln, funopen, fpurge, readpassphrase (RPP_STDIN), closefrom,
#     getpeereid on a socketpair, pidfile (a child sees the parent's pid),
#     flopen (a child cannot take the lock), the sort functions, stringlist,
#     <sys/queue.h>, <sys/tree.h>, <bitstring.h>, <sys/endian.h>, wcslcpy,
#     user_from_uid/uid_from_user, getprogname/setprogname, setproctitle (seen in
#     /proc/self/cmdline), warnc, and MD5 through <bsd/md5.h>;
#   - the overlay (libbsd-overlay.pc's flags alone): the same functions through
#     <string.h>, <stdlib.h>, <unistd.h>, <sys/queue.h> (TAILQ_FOREACH_SAFE,
#     which glibc's lacks) and <md5.h>, which must be the overlay's
#     include/bsd/md5.h, its #include_next opening libmd's include/md5.h (the
#     compiler's -H list of opened headers says which files were read);
#   - libbsd-ctor.pc: setproctitle() with no setproctitle_init() call;
#   - (shared) a consumer linked with lib/libbsd.so by its full path and no
#     -L, as Meson's dependency('libbsd') links it: strlcpy and MD5.
# The compiler runs without CPATH, C_INCLUDE_PATH and LIBRARY_PATH, so only
# the flags the .pc files give count.  lib/libbsd.so is an ld script; a shared
# build's must say GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0)), naming no
# directory, the links must take both files from the copy, and the consumers'
# MD5 calls must bind to libmd.so.0 (LIBMD_0.0), not to libbsd's deprecated
# wrappers, while the ctor consumer, which calls no MD5 function, must not
# need libmd.so.0 even when linked with --no-as-needed.  libbsd.so.0 must need
# only libmd.so.0 and libc, with no RUNPATH that is not $ORIGIN-relative, and
# load the moved copy's libmd (not a libmd0 the host has in /usr/lib); a
# static build's consumers must not need libbsd.so at all.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
D="${CVC_DEPS_PREFIX:-${P}}"
D="${D%/}"
echo "-- libbsd test (${CVC_PLATFORM:-linux}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for h in bsd.h bitstring.h err.h getopt.h grp.h inttypes.h libutil.h md5.h nlist.h pwd.h \
         readpassphrase.h stdio.h stdlib.h string.h stringlist.h timeconv.h unistd.h vis.h \
         wchar.h netinet/ip_icmp.h sys/bitstring.h sys/cdefs.h sys/endian.h sys/param.h \
         sys/poll.h sys/queue.h sys/time.h sys/tree.h; do
    test -f "${P}/include/bsd/${h}" || fail "include/bsd/${h} missing"
done
for pc in libbsd libbsd-overlay libbsd-ctor; do
    f="${P}/lib/pkgconfig/${pc}.pc"
    test -f "${f}" || fail "lib/pkgconfig/${pc}.pc missing"
    grep -q '^Version: 0\.12\.2$' "${f}" || fail "${pc}.pc is not version 0.12.2"
    if grep -q -F "${P}" "${f}"; then
        fail "${pc}.pc names the install directory ${P}"
    fi
done
test -f "${P}/lib/libbsd-ctor.a" || fail "lib/libbsd-ctor.a missing"
for m in man3/strlcpy.3bsd man3/md5.3bsd man3/setproctitle.3bsd man3/arc4random.3bsd \
         man3/readpassphrase.3bsd man3/queue.3bsd man7/libbsd.7; do
    test -f "${P}/share/man/${m}" || fail "share/man/${m} missing"
done
[[ -z "$(find "${P}" -name '*.la')" ]] || fail "libtool archives installed"

if [[ -e "${P}/lib/libbsd.so.0" ]]; then
    link=shared
    # lib/libbsd.so: GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0)), no
    # directory, and no -lmd (which only the library search path would find).
    script="$(cat "${P}/lib/libbsd.so")"
    grep -q '^/\* GNU ld script' <<<"${script}" || fail "lib/libbsd.so is not an ld script"
    grep -q -x -F 'GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0))' <<<"${script}" \
        || fail "lib/libbsd.so does not say GROUP(libbsd.so.0.12.2 AS_NEEDED(libmd.so.0)):"$'\n'"${script}"
    if grep -q -E '(^|[[:space:](])-l' <<<"$(grep -v '^ *\(/\*\| \*\)' <<<"${script}")"; then
        fail "lib/libbsd.so names a library with -l:"$'\n'"${script}"
    fi
    if grep -q '/' <<<"$(grep -v '^ *\(/\*\| \*\)' <<<"${script}")"; then
        fail "lib/libbsd.so names a directory:"$'\n'"${script}"
    fi
    [[ "$(readlink -f "${P}/lib/libbsd.so.0")" == "$(cd "${P}/lib" && pwd -P)/libbsd.so.0.12.2" ]] \
        || fail "lib/libbsd.so.0 does not lead to libbsd.so.0.12.2"
elif [[ -f "${P}/lib/libbsd.a" ]]; then
    link=static
    [[ -z "$(find "${P}/lib" -maxdepth 1 -name 'libbsd*.so*')" ]] || fail "a static build installed lib/libbsd*.so*"
else
    fail "neither lib/libbsd.so.0 nor lib/libbsd.a installed"
fi
ok "headers, libbsd.pc, libbsd-overlay.pc, libbsd-ctor.pc (0.12.2, no absolute prefix), libbsd-ctor.a, man pages and the ${link} library present"

case "${CVC_PLATFORM:-linux}" in
    linux) ;;
    *) ok "no consumer build on ${CVC_PLATFORM}"; exit 0 ;;
esac

command -v pkg-config >/dev/null 2>&1 || fail "pkg-config not on PATH (a build dependency)"
CC_BIN="${CC:-cc}"
command -v "${CC_BIN}" >/dev/null 2>&1 || fail "no C compiler (${CC_BIN})"

# The copy: this package's tree plus libmd's files from the deps prefix, as a
# consumer's prefix holds them (libmd is a runtime dependency).
compgen -G "${D}/lib/libmd.*" >/dev/null || fail "libmd is not in ${D}/lib (a runtime dependency)"
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
mkdir -p "${T}/copy"
cp -Rp "${P}/." "${T}/copy/"
M="${T}/copy"
mkdir -p "${M}/lib/pkgconfig" "${M}/include" "${M}/bin"
cp -Pp "${D}"/lib/libmd.* "${M}/lib/"
cp -p "${D}/lib/pkgconfig/libmd.pc" "${M}/lib/pkgconfig/"
for h in md2.h md4.h md5.h ripemd.h rmd160.h sha.h sha1.h sha2.h sha256.h sha512.h sha3.h; do
    cp -p "${D}/include/${h}" "${M}/include/"
done
# The copy must not depend on where it came from.
for f in "${M}"/lib/pkgconfig/*.pc "${M}/lib/libbsd.so"; do
    [[ -f "${f}" ]] || continue
    if grep -q -F -e "${P}" -e "${D}" "${f}"; then
        fail "${f#"${M}"/} names ${P} or ${D}"
    fi
done

# Only the copy's .pc files: PKG_CONFIG_LIBDIR replaces the default search path,
# so a host libbsd-dev cannot answer.
pc() { PKG_CONFIG_LIBDIR="${M}/lib/pkgconfig" PKG_CONFIG_PATH="" pkg-config "$@"; }
for mod in libbsd libbsd-overlay libbsd-ctor; do
    v="$(pc --modversion "${mod}")" || fail "pkg-config cannot read the copy's ${mod}.pc"
    [[ "${v}" == "0.12.2" ]] || fail "pkg-config says ${mod} ${v}, not 0.12.2"
done
_static=()
[[ "${link}" == static ]] && _static=(--static)
flags() {   # flags MODULE -> cflags[] and libs[]
    read -r -a cflags <<<"$(pc --cflags "$1")"
    read -r -a libs <<<"$(pc ${_static[@]+"${_static[@]}"} --libs "$1")"
}
same_dir() { [[ -d "$1" && "$(cd "$1" && pwd -P)" == "$(cd "$2" && pwd -P)" ]]; }

flags libbsd
_inc="" _libdir=""
for f in "${cflags[@]}"; do [[ "${f}" == -I* ]] && _inc="${f#-I}"; done
for f in "${libs[@]}"; do [[ "${f}" == -L* ]] && _libdir="${f#-L}"; done
same_dir "${_inc}" "${M}/include" || fail "libbsd.pc's include directory '${_inc}' is not the copy's include/"
same_dir "${_libdir}" "${M}/lib" || fail "libbsd.pc's library directory '${_libdir}' is not the copy's lib/"
ok "pkg-config reads the copy's libbsd.pc: ${cflags[*]} ${libs[*]}"
bsd_cflags=("${cflags[@]}") bsd_libs=("${libs[@]}")

flags libbsd-overlay
# -isystem include/bsd, then -isystem include: include/bsd/md5.h does
# #include_next <md5.h>, which a distribution's libmd-dev answers from
# /usr/include and cvcpkg's libmd from the prefix's include/ (build.sh adds
# that directory to upstream's Cflags).  Nothing else: the overlay consumer is
# compiled with these flags alone.
_isys=()
for (( i = 0; i < ${#cflags[@]}; i++ )); do
    [[ "${cflags[i]}" == -isystem ]] && _isys+=("${cflags[i+1]:-}")
    [[ "${cflags[i]}" == -I* ]] && fail "libbsd-overlay.pc gives ${cflags[i]}, which would come before the overlay"
done
{ [[ ${#_isys[@]} -eq 2 ]] && same_dir "${_isys[0]}" "${M}/include/bsd" && same_dir "${_isys[1]}" "${M}/include"; } \
    || fail "libbsd-overlay.pc's -isystem directories are not the copy's include/bsd/ then include/: ${cflags[*]}"
printf '%s\n' "${cflags[@]}" | grep -q -x -e '-DLIBBSD_OVERLAY' || fail "libbsd-overlay.pc does not define LIBBSD_OVERLAY"
ovl_cflags=("${cflags[@]}") ovl_libs=("${libs[@]}")
ok "pkg-config reads the copy's libbsd-overlay.pc: ${cflags[*]} ${libs[*]}"

flags libbsd-ctor
printf '%s\n' "${libs[@]}" | grep -q -x -e '-lbsd-ctor' || fail "libbsd-ctor.pc does not link -lbsd-ctor"
printf '%s\n' "${libs[@]}" | grep -q -x -e '-lbsd' || fail "libbsd-ctor.pc does not bring in libbsd (Requires: libbsd)"
ctor_cflags=("${cflags[@]}") ctor_libs=("${libs[@]}")
ok "pkg-config reads the copy's libbsd-ctor.pc: ${cflags[*]} ${libs[*]}"

cat > "${T}/check.c" <<'C'
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wchar.h>

#include <bsd/bitstring.h>
#include <bsd/err.h>
#include <bsd/grp.h>
#include <bsd/inttypes.h>
#include <bsd/libutil.h>
#include <bsd/md5.h>
#include <bsd/pwd.h>
#include <bsd/readpassphrase.h>
#include <bsd/stdio.h>
#include <bsd/stdlib.h>
#include <bsd/string.h>
#include <bsd/stringlist.h>
#include <bsd/sys/endian.h>
#include <bsd/sys/queue.h>
#include <bsd/sys/tree.h>
#include <bsd/unistd.h>
/* The historical (OpenBSD) strnvis() argument order, libbsd's default; saying
 * so silences the header's #warning.  Only strvis/strvisx/strunvis are used. */
#define LIBBSD_OPENBSD_VIS
#include <bsd/vis.h>
#include <bsd/wchar.h>

extern char **environ;

static int failures;

#define CHECK(cond, ...) do { \
    if (!(cond)) { \
        fprintf(stderr, "  %s:%d: ", __FILE__, __LINE__); \
        fprintf(stderr, __VA_ARGS__); \
        fputc('\n', stderr); \
        failures++; \
    } \
} while (0)
#define CHECK_STR(got, want) do { \
    const char *g_ = (got), *w_ = (want); \
    CHECK(g_ != NULL && strcmp(g_, w_) == 0, "%s: got \"%s\", want \"%s\"", #got, g_ ? g_ : "(null)", w_); \
} while (0)

static int cmp_int(const void *a, const void *b)
{
    int x = *(const int *)a, y = *(const int *)b;
    return (x > y) - (x < y);
}

struct tq { int v; TAILQ_ENTRY(tq) link; };
TAILQ_HEAD(tqhead, tq);

struct rbn { int key; RB_ENTRY(rbn) link; };
static int rbn_cmp(struct rbn *a, struct rbn *b) { return (a->key > b->key) - (a->key < b->key); }
RB_HEAD(rbtree, rbn);
/* Not RB_GENERATE_STATIC: that marks the functions __unused, which libbsd's
 * <bsd/sys/cdefs.h> leaves undefined (Linux headers use the name). */
RB_GENERATE(rbtree, rbn, link, rbn_cmp)

static const char fun_text[] = "from a funopen cookie\n";
static int fun_read(void *cookie, char *buf, int len)
{
    size_t *off = cookie, left = sizeof fun_text - 1 - *off;
    size_t n = (size_t)len < left ? (size_t)len : left;
    memcpy(buf, fun_text + *off, n);
    *off += n;
    return (int)n;
}

static char *slurp(const char *path, char *buf, size_t size)
{
    FILE *f = fopen(path, "r");
    size_t n;
    if (f == NULL)
        return NULL;
    n = fread(buf, 1, size - 1, f);
    fclose(f);
    buf[n] = '\0';
    return buf;
}

int main(int argc, char **argv, char **envp)
{
    char buf[256], buf2[1024];
    const char *errstr;
    const char *dir;
    int rstatus;

    if (argc != 2) {
        fprintf(stderr, "usage: %s SCRATCH-DIR < passphrase\n", argv[0]);
        return 2;
    }
    dir = argv[1];

    /* The program name, from the C library's invocation name. */
    CHECK_STR(getprogname(), "libbsd-check");

    /* String functions. */
    CHECK(strlcpy(buf, "hello world", 6) == 11, "strlcpy return");
    CHECK_STR(buf, "hello");
    CHECK(strlcat(buf, ", world!", 9) == 13, "strlcat return");
    CHECK_STR(buf, "hello, w");
    CHECK(strnstr("Foo Bar Baz", "Bar", 7) != NULL, "strnstr within 7");
    CHECK(strnstr("Foo Bar Baz", "Bar", 6) == NULL, "strnstr within 6");
    {
        wchar_t w[3];
        CHECK(wcslcpy(w, L"hello", 3) == 5 && wcscmp(w, L"he") == 0, "wcslcpy");
    }

    /* strtonum and strtoi/strtou. */
    CHECK(strtonum("42", 0, 100, &errstr) == 42 && errstr == NULL, "strtonum 42");
    CHECK(strtonum("101", 0, 100, &errstr) == 0 && errstr && strcmp(errstr, "too large") == 0, "strtonum too large");
    CHECK(strtonum("-1", 0, 100, &errstr) == 0 && errstr && strcmp(errstr, "too small") == 0, "strtonum too small");
    CHECK(strtonum("4x", 0, 100, &errstr) == 0 && errstr && strcmp(errstr, "invalid") == 0, "strtonum invalid");
    CHECK(strtoi("42", NULL, 10, 0, 100, &rstatus) == 42 && rstatus == 0, "strtoi 42");
    CHECK(strtoi("12x", NULL, 10, 0, 100, &rstatus) == 12 && rstatus == ENOTSUP, "strtoi 12x");
    CHECK(strtoi("200", NULL, 10, 0, 100, &rstatus) == 100 && rstatus == ERANGE, "strtoi 200");
    CHECK(strtou("0x1f", NULL, 0, 0, 255, &rstatus) == 31 && rstatus == 0, "strtou 0x1f");

    /* Human-readable numbers. */
    {
        int64_t v = 0;
        uint64_t u = 0;
        humanize_number(buf, 5, 1048576, "", HN_AUTOSCALE, HN_B | HN_NOSPACE | HN_DECIMAL);
        CHECK_STR(buf, "1.0M");
        humanize_number(buf, 7, 1500000, "B", HN_AUTOSCALE, HN_DECIMAL | HN_DIVISOR_1000);
        CHECK_STR(buf, "1.5 MB");
        CHECK(dehumanize_number("10k", &v) == 0 && v == 10240, "dehumanize_number 10k = %lld", (long long)v);
        CHECK(dehumanize_number("-3G", &v) == 0 && v == -3221225472LL, "dehumanize_number -3G");
        CHECK(expand_number("1G", &u) == 0 && u == 1073741824ULL, "expand_number 1G");
        CHECK(expand_number("12q", &u) == -1, "expand_number 12q");
    }

    /* File modes. */
    {
        void *set;
        strmode(S_IFDIR | 0755, buf);
        CHECK_STR(buf, "drwxr-xr-x ");
        strmode(S_IFREG | 04751, buf);
        CHECK_STR(buf, "-rwsr-x--x ");
        set = setmode("u+x,go-w");
        CHECK(set != NULL && getmode(set, 0666) == 0744, "setmode u+x,go-w");
        free(set);
        set = setmode("640");
        CHECK(set != NULL && getmode(set, 0777) == 0640, "setmode 640");
        free(set);
    }

    /* vis(3). */
    {
        unsigned char all[256];
        char enc[256 * 4 + 1], dec[256 + 1];
        int n;
        strvis(buf, "a\tb\n", VIS_CSTYLE | VIS_TAB | VIS_NL);
        CHECK_STR(buf, "a\\tb\\n");
        strvis(buf, "\001", VIS_OCTAL);
        CHECK_STR(buf, "\\001");
        for (n = 0; n < 256; n++)
            all[n] = (unsigned char)n;
        strvisx(enc, (const char *)all, sizeof all, VIS_WHITE | VIS_OCTAL);
        n = strunvis(dec, enc);
        CHECK(n == 256 && memcmp(dec, all, 256) == 0, "strvisx/strunvis round trip (%d bytes)", n);
    }

    /* fmtcheck, getbsize. */
    CHECK_STR(fmtcheck("%d apples", "%d"), "%d apples");
    CHECK_STR(fmtcheck("%s apples", "%d"), "%d");
    {
        int hlen;
        long bs;
        char *h;
        unsetenv("BLOCKSIZE");
        h = getbsize(&hlen, &bs);
        CHECK(bs == 512 && h && strcmp(h, "512-blocks") == 0, "getbsize default");
        setenv("BLOCKSIZE", "1K", 1);
        h = getbsize(&hlen, &bs);
        CHECK(bs == 1024 && h && strcmp(h, "1K-blocks") == 0, "getbsize 1K");
    }

    /* Allocation. */
    {
        unsigned char *p;
        volatile size_t half = SIZE_MAX / 2 + 1;   /* not a constant the compiler rejects */
        errno = 0;
        CHECK(reallocarray(NULL, half, 2) == NULL && errno == ENOMEM, "reallocarray overflow");
        p = calloc(4, 1);
        memset(p, 'x', 4);
        p = recallocarray(p, 4, 8, 1);
        CHECK(p && memcmp(p, "xxxx\0\0\0\0", 8) == 0, "recallocarray zero-fills");
        freezero(p, 8);
        explicit_bzero(buf, sizeof buf);
        CHECK(buf[0] == 0 && buf[sizeof buf - 1] == 0, "explicit_bzero");
    }

    /* arc4random. */
    {
        int seen[6] = { 0 }, i, all = 1;
        unsigned char a[32], b[32];
        for (i = 0; i < 2000; i++) {
            uint32_t r = arc4random_uniform(6);
            if (r >= 6) { all = 0; break; }
            seen[r]++;
        }
        for (i = 0; i < 6; i++)
            all = all && seen[i] > 0;
        CHECK(all, "arc4random_uniform(6) stays in 0..5 and hits each");
        arc4random_buf(a, sizeof a);
        arc4random_buf(b, sizeof b);
        CHECK(memcmp(a, b, sizeof a) != 0, "arc4random_buf returns the same bytes twice");
    }

    /* Streams: fgetln, fparseln, funopen, fpurge. */
    {
        static const char text[] = "alpha\nbeta";
        static const char conf[] = "# c\nline 1\nline 2 \\\nline 3 # Comment\n";
        FILE *f = fmemopen((void *)text, sizeof text - 1, "r");
        size_t len = 0, lineno = 0, off = 0;
        char *l;
        /* fgetln is marked deprecated (use getline); it is still exported. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
        l = fgetln(f, &len);
        CHECK(l && len == 6 && memcmp(l, "alpha\n", 6) == 0, "fgetln line 1");
        l = fgetln(f, &len);
        CHECK(l && len == 4 && memcmp(l, "beta", 4) == 0, "fgetln line 2");
        CHECK(fgetln(f, &len) == NULL, "fgetln at EOF");
#pragma GCC diagnostic pop
        fclose(f);

        f = fmemopen((void *)conf, sizeof conf - 1, "r");
        l = fparseln(f, &len, &lineno, NULL, 0);
        CHECK(l && strcmp(l, "line 1") == 0 && lineno == 2, "fparseln 1: \"%s\" at %zu", l ? l : "", lineno);
        free(l);
        l = fparseln(f, &len, &lineno, NULL, 0);
        CHECK(l && strcmp(l, "line 2 line 3 ") == 0 && lineno == 4, "fparseln 2: \"%s\" at %zu", l ? l : "", lineno);
        free(l);
        fclose(f);

        f = funopen(&off, fun_read, NULL, NULL, NULL);
        CHECK(f && fgets(buf, sizeof buf, f) && strcmp(buf, fun_text) == 0, "funopen read");
        if (f)
            fclose(f);

        snprintf(buf2, sizeof buf2, "%s/fpurge", dir);
        f = fopen(buf2, "w");
        fputs("discarded", f);
        CHECK(fpurge(f) == 0, "fpurge");
        fputs("kept", f);
        fclose(f);
        CHECK_STR(slurp(buf2, buf, sizeof buf), "kept");
    }

    /* readpassphrase from stdin. */
    CHECK(readpassphrase("", buf, sizeof buf, RPP_STDIN) != NULL, "readpassphrase");
    CHECK_STR(buf, "s3cret pass");

    /* File descriptors: closefrom, getpeereid. */
    {
        int fd = open("/dev/null", O_RDONLY), sv[2], i, closed = 1;
        uid_t uid;
        gid_t gid;
        dup2(fd, 40);
        dup2(fd, 41);
        dup2(fd, 45);
        closefrom(40);
        for (i = 40; i <= 45; i++)
            closed = closed && fcntl(i, F_GETFD) == -1 && errno == EBADF;
        CHECK(closed, "closefrom(40) left a descriptor open");
        CHECK(fd < 40 && fcntl(fd, F_GETFD) != -1, "closefrom(40) closed a lower descriptor");
        close(fd);
        CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, sv) == 0, "socketpair");
        CHECK(getpeereid(sv[0], &uid, &gid) == 0 && uid == geteuid() && gid == getegid(), "getpeereid");
        close(sv[0]);
        close(sv[1]);
    }

    /* pidfile and flopen, against a child process. */
    {
        char path[512], lock[512];
        pid_t other = 0, me = getpid(), child;
        struct pidfh *pfh;
        int fd, status;
        snprintf(path, sizeof path, "%s/check.pid", dir);
        snprintf(lock, sizeof lock, "%s/check.lock", dir);
        pfh = pidfile_open(path, 0600, &other);
        CHECK(pfh != NULL, "pidfile_open: %s", strerror(errno));
        CHECK(pfh && pidfile_write(pfh) == 0, "pidfile_write");
        snprintf(buf2, sizeof buf2, "%u", (unsigned)me);
        CHECK_STR(slurp(path, buf, sizeof buf), buf2);
        fd = flopen(lock, O_RDWR | O_CREAT, 0600);
        CHECK(fd >= 0, "flopen: %s", strerror(errno));
        child = fork();
        if (child == 0) {
            struct pidfh *again = pidfile_open(path, 0600, &other);
            int rc = 0;
            if (again != NULL || errno != EEXIST || other != me)
                rc |= 1;
            if (flopen(lock, O_RDWR | O_NONBLOCK) != -1 || errno != EWOULDBLOCK)
                rc |= 2;
            _exit(rc);
        }
        CHECK(child > 0 && waitpid(child, &status, 0) == child, "fork/waitpid");
        CHECK(WIFEXITED(status) && (WEXITSTATUS(status) & 1) == 0, "a second pidfile_open did not see the running pid");
        CHECK(WIFEXITED(status) && (WEXITSTATUS(status) & 2) == 0, "a second flopen took the lock");
        close(fd);
        CHECK(pfh && pidfile_remove(pfh) == 0 && access(path, F_OK) == -1, "pidfile_remove");
    }

    /* Sorting. */
    {
        int a[] = { 5, 3, 9, 1, 7, 2, 8 }, b[] = { 5, 3, 9, 1, 7, 2, 8 }, want[] = { 1, 2, 3, 5, 7, 8, 9 };
        const unsigned char *s[] = { (const unsigned char *)"pear", (const unsigned char *)"apple",
                                     (const unsigned char *)"fig", (const unsigned char *)"banana" };
        CHECK(heapsort(a, 7, sizeof a[0], cmp_int) == 0 && memcmp(a, want, sizeof want) == 0, "heapsort");
        CHECK(mergesort(b, 7, sizeof b[0], cmp_int) == 0 && memcmp(b, want, sizeof want) == 0, "mergesort");
        CHECK(radixsort(s, 4, NULL, '\0') == 0
              && strcmp((const char *)s[0], "apple") == 0 && strcmp((const char *)s[1], "banana") == 0
              && strcmp((const char *)s[2], "fig") == 0 && strcmp((const char *)s[3], "pear") == 0,
              "radixsort");
    }

    /* stringlist. */
    {
        StringList *sl = sl_init();
        sl_add(sl, strdup("one"));
        sl_add(sl, strdup("two"));
        sl_add(sl, strdup("three"));
        CHECK(sl->sl_cur == 3 && sl_find(sl, "two") != NULL && sl_find(sl, "four") == NULL, "stringlist");
        sl_free(sl, 1);
    }

    /* <sys/queue.h>, <sys/tree.h>, <bitstring.h>, <sys/endian.h>. */
    {
        struct tqhead head = TAILQ_HEAD_INITIALIZER(head);
        struct tq nodes[6], *n, *tmp;
        struct rbtree tree = RB_INITIALIZER(&tree);
        struct rbn keys[50], *r;
        int i, count = 0, sum = 0, prev = -1, sorted = 1, v = -1;
        bitstr_t bit_decl(bits, 100);
        unsigned char e[4];
        for (i = 0; i < 6; i++) {
            nodes[i].v = i;
            TAILQ_INSERT_TAIL(&head, &nodes[i], link);
        }
        TAILQ_FOREACH_SAFE(n, &head, link, tmp)
            if (n->v % 2 == 0)
                TAILQ_REMOVE(&head, n, link);
        TAILQ_FOREACH(n, &head, link) {
            count++;
            sum += n->v;
        }
        CHECK(count == 3 && sum == 9, "TAILQ: %d nodes summing to %d", count, sum);
        for (i = 0; i < 50; i++) {
            keys[i].key = (i * 37) % 50;
            RB_INSERT(rbtree, &tree, &keys[i]);
        }
        RB_FOREACH(r, rbtree, &tree) {
            sorted = sorted && r->key > prev;
            prev = r->key;
        }
        CHECK(sorted && RB_MIN(rbtree, &tree)->key == 0 && RB_MAX(rbtree, &tree)->key == 49, "RB tree");
        bit_nclear(bits, 0, 99);
        bit_set(bits, 42);
        bit_ffs(bits, 100, &v);
        CHECK(v == 42 && bit_test(bits, 42) && !bit_test(bits, 41), "bitstring");
        be32enc(e, 0x01020304);
        CHECK(e[0] == 1 && e[3] == 4 && le32dec(e) == 0x04030201, "endian");
    }

    /* The password and group caches. */
    {
        uid_t uid = 1;
        gid_t gid = 1;
        CHECK_STR(user_from_uid(0, 0), "root");
        CHECK(uid_from_user("root", &uid) == 0 && uid == 0, "uid_from_user root");
        CHECK(gid_from_group(group_from_gid(0, 0), &gid) == 0 && gid == 0, "gid_from_group");
    }

    /* MD5 through <bsd/md5.h>, from libmd. */
    CHECK_STR(MD5Data((const uint8_t *)"abc", 3, buf), "900150983cd24fb0d6963f7d28e17f72");

    /* warnc, to stderr (test.sh reads it). */
    warnc(ENOENT, "warnc %d", 7);

    /* setprogname, then setproctitle: argv[0] and /proc/self/cmdline. */
    setproctitle_init(argc, argv, envp);
    setproctitle("-%s ok", "title");
    CHECK_STR(argv[0], "title ok");
    {
        FILE *f = fopen("/proc/self/cmdline", "r");
        size_t n = f ? fread(buf2, 1, sizeof buf2 - 1, f) : 0;
        if (f)
            fclose(f);
        buf2[n] = '\0';
        CHECK(strcmp(buf2, "title ok") == 0, "/proc/self/cmdline is \"%s\"", buf2);
    }
    setprogname("renamed");
    CHECK_STR(getprogname(), "renamed");
    CHECK(environ != NULL && getenv("BLOCKSIZE") && strcmp(getenv("BLOCKSIZE"), "1K") == 0,
          "the environment after setproctitle_init");

    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("all libbsd checks pass");
    return 0;
}
C

cat > "${T}/overlay.c" <<'C'
/* The same functions through the system headers' names (libbsd-overlay.pc). */
#include <sys/types.h>
#include <sys/queue.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <libutil.h>
#include <md5.h>

struct item { int v; TAILQ_ENTRY(item) link; };
TAILQ_HEAD(items, item);

int main(void)
{
    char buf[64];
    const char *errstr = NULL;
    struct items head = TAILQ_HEAD_INITIALIZER(head);
    struct item it[4], *n, *tmp;
    int i, left = 0, failures = 0;

    if (strlcpy(buf, "overlay", 5) != 7 || strcmp(buf, "over") != 0)
        failures++, fprintf(stderr, "  strlcpy\n");
    if (strtonum("17", 1, 20, &errstr) != 17 || errstr != NULL)
        failures++, fprintf(stderr, "  strtonum\n");
    if (arc4random_uniform(1) != 0)
        failures++, fprintf(stderr, "  arc4random_uniform\n");
    if (strcmp(getprogname(), "libbsd-overlay") != 0)
        failures++, fprintf(stderr, "  getprogname: %s\n", getprogname());
    humanize_number(buf, 5, 2048, "", HN_AUTOSCALE, HN_B | HN_NOSPACE | HN_DECIMAL);
    if (strcmp(buf, "2.0K") != 0)
        failures++, fprintf(stderr, "  humanize_number: %s\n", buf);
    if (strcmp(MD5Data((const uint8_t *)"abc", 3, buf), "900150983cd24fb0d6963f7d28e17f72") != 0)
        failures++, fprintf(stderr, "  MD5Data: %s\n", buf);
    /* TAILQ_FOREACH_SAFE is libbsd's <sys/queue.h>; glibc's has no such macro. */
    for (i = 0; i < 4; i++) {
        it[i].v = i;
        TAILQ_INSERT_TAIL(&head, &it[i], link);
    }
    TAILQ_FOREACH_SAFE(n, &head, link, tmp)
        if (n->v < 2)
            TAILQ_REMOVE(&head, n, link);
    TAILQ_FOREACH(n, &head, link)
        left++;
    if (left != 2)
        failures++, fprintf(stderr, "  TAILQ_FOREACH_SAFE: %d left\n", left);
    closefrom(3);
    if (failures)
        return 1;
    puts("overlay checks pass");
    return 0;
}
C

cat > "${T}/ctor.c" <<'C'
/* setproctitle() with no setproctitle_init(): libbsd-ctor.a's constructor does it. */
#include <stdio.h>
#include <string.h>
#include <bsd/unistd.h>

int main(int argc, char **argv)
{
    char cmd[256];
    FILE *f;
    size_t n;
    (void)argc;
    setproctitle("-%s", "ctor title");
    f = fopen("/proc/self/cmdline", "r");
    n = f ? fread(cmd, 1, sizeof cmd - 1, f) : 0;
    if (f)
        fclose(f);
    cmd[n] = '\0';
    if (strcmp(argv[0], "ctor title") != 0 || strcmp(cmd, "ctor title") != 0) {
        fprintf(stderr, "  argv[0] \"%s\", /proc/self/cmdline \"%s\"\n", argv[0], cmd);
        return 1;
    }
    puts("ctor checks pass");
    return 0;
}
C

cat > "${T}/fullpath.c" <<'C'
/* Linked with lib/libbsd.so by its full path and no -L (Meson's way). */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <bsd/md5.h>
#include <bsd/string.h>

int main(void)
{
    char buf[64];
    if (strlcpy(buf, "full path", 5) != 9 || strcmp(buf, "full") != 0) {
        fprintf(stderr, "  strlcpy\n");
        return 1;
    }
    if (strcmp(MD5Data((const uint8_t *)"abc", 3, buf), "900150983cd24fb0d6963f7d28e17f72") != 0) {
        fprintf(stderr, "  MD5Data: %s\n", buf);
        return 1;
    }
    puts("full-path link checks pass");
    return 0;
}
C

# The compiler sees only the flags given here: no CPATH or C_INCLUDE_PATH to
# find libmd's headers, no LIBRARY_PATH to find libmd.so.0.
cc_only() { env -u CPATH -u C_INCLUDE_PATH -u LIBRARY_PATH "${CC_BIN}" "$@"; }

# Which md5.h the overlay consumer reads: -H lists each header the compiler
# opens, one dot per level of nesting.  overlay.c's <md5.h> must be the copy's
# include/bsd/md5.h, whose #include_next opens the copy's include/md5.h
# (libmd's), and no other md5.h.
cc_only -E -H "${ovl_cflags[@]}" "${T}/overlay.c" -o /dev/null 2>"${T}/overlay.headers" \
    || fail "overlay.c does not compile with libbsd-overlay.pc's flags alone:"$'\n'"$(cat "${T}/overlay.headers")"
md5s=""
while read -r dots f; do
    md5s+="${#dots}:$(cd "$(dirname "${f}")" && pwd -P)/$(basename "${f}") "
done < <(grep -E '^\.+ .*/md5\.h$' "${T}/overlay.headers")
Mc="$(cd "${M}" && pwd -P)"
[[ "${md5s}" == "1:${Mc}/include/bsd/md5.h 2:${Mc}/include/md5.h " ]] \
    || fail "overlay.c's <md5.h> is not the copy's include/bsd/md5.h opening its include/md5.h (${md5s:-no md5.h}):"$'\n'"$(cat "${T}/overlay.headers")"
ok "overlay.c's <md5.h> is the overlay's include/bsd/md5.h, whose #include_next opens libmd's include/md5.h"

# $ORIGIN/../lib, as a tool in the prefix's bin/ would link.  Single-quoted: the
# compiler gets the literal $ORIGIN.  (libbsd itself installs no bin/.)  -t
# traces the files the linker opens, to see where the ld script led it.
build() {   # build NAME SOURCE CFLAGS... -- LIBS...
    local name="$1" src="$2" c=() l=()
    shift 2
    while [[ $# -gt 0 && "$1" != -- ]]; do c+=("$1"); shift; done
    shift
    l=("$@")
    cc_only -O2 -Wall -Werror "${c[@]}" "${src}" -o "${M}/bin/${name}" \
        "${l[@]}" -Wl,-rpath,'$ORIGIN/../lib' -Wl,-t > "${T}/${name}.trace" 2>&1 \
        || fail "${name} does not build against the copy:"$'\n'"$(cat "${T}/${name}.trace")"
}
build libbsd-check "${T}/check.c" "${bsd_cflags[@]}" -- "${bsd_libs[@]}"
build libbsd-overlay "${T}/overlay.c" "${ovl_cflags[@]}" -- "${ovl_libs[@]}"
# --no-as-needed, GNU ld's own default (Ubuntu's GCC passes --as-needed,
# upstream GCC does not): libmd.so.0 must still not be needed by a consumer
# that calls no MD5 function, which then only the ld script's AS_NEEDED()
# ensures.
build libbsd-ctor-check "${T}/ctor.c" "${ctor_cflags[@]}" -- -Wl,--no-as-needed "${ctor_libs[@]}"
consumers=(libbsd-check libbsd-overlay libbsd-ctor-check)
built="<bsd/...>, the overlay, libbsd-ctor"
if [[ "${link}" == shared ]]; then
    # pkgconfig/../../lib/libbsd.so is the path Meson makes of libbsd.pc's
    # -L<libdir> -lbsd; it passes no -L.  The script's directory is the only
    # place the linker finds libbsd.so.0.12.2 and libmd.so.0 in the copy.
    build libbsd-fullpath "${T}/fullpath.c" "${bsd_cflags[@]}" -- "${M}/lib/pkgconfig/../../lib/libbsd.so"
    consumers+=(libbsd-fullpath)
    built+=", lib/libbsd.so by full path with no -L"
fi
ok "consumers build against the copy's headers and ${link} library (${built})"

if [[ "${link}" == shared ]]; then
    # The linker followed lib/libbsd.so to the copy's libbsd.so.0.12.2, and its
    # AS_NEEDED(libmd.so.0) to the copy's libmd.so.0, in every link (ld opens an
    # AS_NEEDED file whether or not it then records it as needed).
    Mlib="$(cd "${M}/lib" && pwd -P)"
    for name in "${consumers[@]}"; do
        took=""
        while IFS= read -r f; do
            took+="$(cd "$(dirname "${f}")" && pwd -P)/$(basename "${f}") "
        done < <(grep -E '/libbsd\.so\.0\.12\.2$|/libmd\.so(\.[0-9.]+)?$' "${T}/${name}.trace")
        for want in libbsd.so.0.12.2 libmd.so.0; do
            [[ " ${took}" == *" ${Mlib}/${want} "* ]] \
                || fail "${name}: the link did not take the copy's ${want}:"$'\n'"$(cat "${T}/${name}.trace")"
        done
        for f in ${took}; do
            [[ "$(dirname "${f}")" == "${Mlib}" ]] || fail "${name}: the link took ${f}, outside the copy"
        done
    done
    ok "the ld script lib/libbsd.so led the linker to the copy's libbsd.so.0.12.2 and libmd.so.0"
fi

# Move the copy, so nothing can come from where the consumers were linked.
mv "${M}" "${T}/moved"
M="${T}/moved"

run() { env -u LD_LIBRARY_PATH -u LD_PRELOAD "$@"; }
mkdir -p "${T}/scratch"
out="$(printf 's3cret pass\n' | run "${M}/bin/libbsd-check" "${T}/scratch" 2>"${T}/check.err")" \
    || fail "libbsd checks, from the moved copy:"$'\n'"${out}"$'\n'"$(cat "${T}/check.err")"
grep -q -x -F 'libbsd-check: warnc 7: No such file or directory' "${T}/check.err" \
    || fail "warnc did not print the expected line:"$'\n'"$(cat "${T}/check.err")"
ok "strlcpy ... setproctitle, pidfile, flopen, closefrom, readpassphrase, vis, humanize, MD5 (${out})"
out="$(run "${M}/bin/libbsd-overlay" 2>&1)" || fail "overlay checks, from the moved copy:"$'\n'"${out}"
ok "the overlay headers (${out})"
out="$(run "${M}/bin/libbsd-ctor-check" 2>&1)" || fail "libbsd-ctor checks, from the moved copy:"$'\n'"${out}"
ok "libbsd-ctor (${out})"
if [[ "${link}" == shared ]]; then
    out="$(run "${M}/bin/libbsd-fullpath" 2>&1)" || fail "full-path link checks, from the moved copy:"$'\n'"${out}"
    ok "lib/libbsd.so linked by full path (${out})"
fi

if [[ "${link}" == shared ]]; then
    Mreal="$(cd "${M}/lib" && pwd -P)"
    for name in "${consumers[@]}"; do
        deps="$(env -u LD_LIBRARY_PATH ldd "${M}/bin/${name}")"
        for so in libbsd.so.0 libmd.so.0; do
            resolved="$(sed -n "s/^[[:space:]]*${so//./\\.} => \([^ ]*\).*/\1/p" <<<"${deps}")"
            [[ -n "${resolved}" ]] || fail "${name} does not load ${so}:"$'\n'"${deps}"
            [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "${Mreal}" ]] \
                || fail "${name} loads ${so} from '${resolved}', not the moved prefix"
        done
        # Its MD5 calls (or, for the ctor check, none) bind to libmd, not to
        # libbsd's deprecated LIBBSD_0.0 wrappers.
        syms="$(readelf --dyn-syms -W "${M}/bin/${name}")"
        if grep -q 'MD5[A-Za-z]*@LIBBSD' <<<"${syms}"; then
            fail "${name} binds MD5 functions to libbsd's deprecated wrappers"
        fi
    done
    # The consumers that call MD5Data need libmd.so.0 and take it from there
    # (LIBMD_0.0); the ctor check, which does not, does not need it.
    for name in "${consumers[@]}"; do
        dyn="$(readelf -d "${M}/bin/${name}")"
        needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
        if [[ "${name}" == libbsd-ctor-check ]]; then
            if grep -q -x 'libmd\.so\.0' <<<"${needed}"; then
                fail "${name} calls no MD5 function but needs libmd.so.0: AS_NEEDED(libmd.so.0) was not honoured"
            fi
            continue
        fi
        grep -q -x 'libmd\.so\.0' <<<"${needed}" || fail "${name} calls MD5Data but does not need libmd.so.0"
        vers="$(readelf -V -W "${M}/bin/${name}")"
        grep -q 'File: libmd\.so\.0' <<<"${vers}" && grep -q 'Name: LIBMD_0\.0' <<<"${vers}" \
            || fail "${name} does not take MD5Data from libmd.so.0 (LIBMD_0.0):"$'\n'"${vers}"
        grep -q 'MD5Data@LIBMD_0\.0' <<<"$(readelf --dyn-syms -W "${M}/bin/${name}")" \
            || fail "${name}'s MD5Data is not libmd's"
    done
    ok "the consumers load libbsd.so.0 and libmd.so.0 from the moved prefix; MD5Data is libmd's (LIBMD_0.0); the ctor check does not need libmd.so.0"

    lib="$(readlink -f "${M}/lib/libbsd.so.0")"
    dyn="$(readelf -d "${lib}")"
    needed="$(sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' <<<"${dyn}")"
    for n in ${needed}; do
        case "${n}" in
            libc.so.*|libmd.so.0) ;;
            *) fail "libbsd.so.0 needs ${n}" ;;
        esac
    done
    grep -q -x 'libmd\.so\.0' <<<"${needed}" || fail "libbsd.so.0 does not need libmd.so.0"
    rpath="$(sed -n 's/.*(\(RUNPATH\|RPATH\)).*\[\(.*\)\]/\2/p' <<<"${dyn}")"
    IFS=: read -r -a entries <<<"${rpath}"
    for e in ${entries[@]+"${entries[@]}"}; do
        [[ "${e}" == '$ORIGIN' || "${e}" == '$ORIGIN/'* ]] \
            || fail "libbsd.so.0 has the RUNPATH entry '${e}'"
    done
    [[ -n "${rpath}" ]] || fail "libbsd.so.0 has no RUNPATH, so it would take libmd.so.0 from the system"
    resolved="$(env -u LD_LIBRARY_PATH ldd "${lib}" | sed -n 's/^[[:space:]]*libmd\.so\.0 => \([^ ]*\).*/\1/p')"
    [[ "$(cd "$(dirname "${resolved}")" && pwd -P)" == "${Mreal}" ]] \
        || fail "libbsd.so.0 on its own loads libmd.so.0 from '${resolved}', not beside it"
    ok "libbsd.so.0 needs only libmd.so.0 and libc, and finds libmd beside it; RUNPATH '${rpath}'"
else
    # From a variable: with pipefail, `readelf | grep -q` fails when grep stops early.
    for name in "${consumers[@]}"; do
        dyn="$(readelf -d "${M}/bin/${name}")"
        if grep -q 'NEEDED.*\[libbsd\.so' <<<"${dyn}"; then
            fail "${name}, a consumer of a static libbsd, needs libbsd.so"
        fi
    done
    ok "the consumers link lib/libbsd.a statically"
fi

# Man page links, if any, are relative, so they move too.
broken="$(find "${M}/share/man" -type l ! -exec test -e {} \; -print)"
[[ -z "${broken}" ]] || fail "man page links broken in the moved prefix: ${broken}"
ok "man pages intact in the moved prefix"

echo "-- libbsd test passed --"
