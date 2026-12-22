#!/bin/sh
# tools/opnsense/collect-inventory.sh: run as root on a FreeBSD host set up with opnsense/tools
# (`make update VERSION=<release>`), with /root/build/portslist.txt holding the image's package
# origins (from its pkg database).  See docs/opnsense-sources.md.
# Inventory of every port the OPNsense 26.7 image needs, run-time and build-only, as
# opnsense/tools' build would see it (the same make.conf, filled from config/26.7/build.conf).
# Read-only against /usr/ports.  Output: /root/build/inv/{closure.txt,ports.tsv,distinfo/,urls/}
set -u
OUT=/root/build/inv
MC=$OUT/make.conf
mkdir -p $OUT/distinfo $OUT/urls
cd /usr/tools/config/26.7 || exit 1
sed -e 's:%%APACHE%%:24:g' -e 's:%%LUA%%:5.4:g' -e 's:%%PERL%%:5.42:g' -e 's:%%PHP%%:85:g' \
    -e 's:%%PYTHON%%:313:g' -e 's:%%RUBY%%:33:g' -e 's:%%SSL%%:openssl35:g' \
    -e 's:%%SRCDIR%%:/usr/src:g' make.conf > $MC
M="make __MAKE_CONF=$MC"
# Closure: the image's origins plus everything they depend on to build and run.
for o in $(cat /root/build/portslist.txt); do
    echo "/usr/ports/$o"
    $M -C /usr/ports/$o all-depends-list 2>>$OUT/errors.log
done | sort -u > $OUT/closure.txt
echo "closure: $(wc -l < $OUT/closure.txt) ports" >> $OUT/progress.log
printf 'origin\tflavor\tpkgname\tportversion\tlicense\tlicense_comb\twww\tdistinfo_file\tdist_subdir\n' > $OUT/ports.tsv
while read -r entry; do
    dir=${entry%@*}; flavor=""
    case "$entry" in *@*) flavor=${entry#*@} ;; esac
    origin=${dir#/usr/ports/}
    key=$(echo "$origin" | tr '/' '_')${flavor:+@$flavor}
    vals=$($M -C $dir ${flavor:+FLAVOR=$flavor} -V PKGNAME -V PORTVERSION -V LICENSE -V LICENSE_COMB \
           -V WWW -V DISTINFO_FILE -V DIST_SUBDIR 2>>$OUT/errors.log | tr '\n' '\t')
    printf '%s\t%s\t%s\n' "$origin" "$flavor" "$vals" >> $OUT/ports.tsv
    di=$($M -C $dir ${flavor:+FLAVOR=$flavor} -V DISTINFO_FILE 2>/dev/null)
    [ -f "$di" ] && cp "$di" "$OUT/distinfo/$key"
    $M -C $dir ${flavor:+FLAVOR=$flavor} fetch-urlall-list > "$OUT/urls/$key" 2>>$OUT/errors.log
done < $OUT/closure.txt
echo "done $(date -u +%FT%TZ)" >> $OUT/progress.log
