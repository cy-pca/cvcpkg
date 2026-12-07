#!/usr/bin/env bash
# recipes/rhash/test.sh -- a C consumer of LibRHash: Tiger("") and the Tiger Tree Hash (TTH) of the
# empty file and of one zero byte, against their published values (Tiger: Anderson and Biham;
# TTH: THEX, base32 as Direct Connect writes it), through rhash_msg and the incremental API.
set -euo pipefail
: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
P="${CVC_INSTALL_DIR%/}"
echo "-- rhash test (${CVC_PLATFORM:-linux}) --"
fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

test -f "${P}/include/rhash.h" || fail "include/rhash.h missing"
test -f "${P}/share/licenses/rhash/COPYING" || fail "the licence is missing"
ok "header and licence present"

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
cat > "${T}/t.c" <<'C'
#include <rhash.h>
#include <stdio.h>
#include <string.h>
static int check(const char *what, unsigned id, const char *msg, size_t len, int flags, const char *want) {
    unsigned char d[64]; char out[130];
    if (rhash_msg(id, msg, len, d) < 0) { printf("FAIL %s: rhash_msg\n", what); return 1; }
    rhash_print_bytes(out, d, rhash_get_digest_size(id), flags);
    if (strcmp(out, want)) { printf("FAIL %s: %s, want %s\n", what, out, want); return 1; }
    printf("  OK: %s = %s\n", what, out); return 0;
}
int main(void) {
    int bad = 0; char zero = 0; unsigned char d[24]; char out[64];
    rhash_library_init();
    bad += check("Tiger(\"\")", RHASH_TIGER, "", 0, RHPR_HEX | RHPR_UPPERCASE,
                 "3293AC630C13F0245F92BBB1766E16167A4E58492DDE73F3");
    bad += check("TTH(empty)", RHASH_TTH, "", 0, RHPR_BASE32 | RHPR_UPPERCASE,
                 "LWPNACQDBZRYXW3VHJVCJ64QBZNGHOHHHZWCLNQ");
    bad += check("TTH(one zero byte)", RHASH_TTH, &zero, 1, RHPR_BASE32 | RHPR_UPPERCASE,
                 "VK54ZIEEVTWNAUI5D5RDFIL37LX2IQNSTAXFKSA");
    rhash ctx = rhash_init(RHASH_TTH);  /* the incremental API, as a streaming caller uses it */
    rhash_update(ctx, &zero, 1);
    rhash_final(ctx, d);
    rhash_free(ctx);
    rhash_print_bytes(out, d, 24, RHPR_BASE32 | RHPR_UPPERCASE);
    if (strcmp(out, "VK54ZIEEVTWNAUI5D5RDFIL37LX2IQNSTAXFKSA")) { printf("FAIL incremental: %s\n", out); bad++; }
    else printf("  OK: incremental TTH\n");
    return bad != 0;
}
C
cc -I"${P}/include" "${T}/t.c" -L"${P}/lib" -lrhash -Wl,-rpath,"${P}/lib" -o "${T}/t" \
    || fail "a consumer doesn't build against librhash"
"${T}/t" || fail "wrong hashes"
ok "Tiger and TTH vectors"
