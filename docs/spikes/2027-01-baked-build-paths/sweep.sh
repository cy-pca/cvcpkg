#!/usr/bin/env bash
# sweep.sh LIST.json OUTDIR — stream every bundle in LIST through scan_tar.py.
set -u
list=$1
out=$2
tools=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out/hits"
python3 -I -c '
import json, sys
for x in json.load(open(sys.argv[1])):
    url = x["archive_url"].replace("http://", "https://", 1).replace("+", "%2B")
    print(x["name"], x["version"], url)
' "$list" | while read -r name ver url; do
    dest="$out/hits/$name.jsonl"
    [ -e "$out/hits/$name.done" ] && continue
    if nice -n 19 ionice -c3 curl -sS --fail --limit-rate 40M --retry 3 "$url" \
        | nice -n 19 zstd -dc \
        | nice -n 19 python3 -I "$tools/scan_tar.py" "$name" "$ver" > "$dest" 2>> "$out/sweep.log"; then
        touch "$out/hits/$name.done"
    else
        echo "FAILED $name $ver" >> "$out/sweep.log"
    fi
done
echo "SWEEP DONE" >> "$out/sweep.log"
