#!/usr/bin/env bash
# gate_sweep.sh LIST.json HITSDIR OUTDIR SRC — re-scan, with the gate's own
# code, every bundle in LIST whose first-pass hits file is non-empty.
set -u
list=$1
hits=$2
out=$3
src=$4
tools=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out/gate"
python3 -I -c '
import json, os, sys
for x in json.load(open(sys.argv[1])):
    h = os.path.join(sys.argv[2], x["name"] + ".jsonl")
    if not os.path.exists(h) or os.path.getsize(h) == 0:
        continue
    url = x["archive_url"].replace("http://", "https://", 1).replace("+", "%2B")
    print(x["name"], x["version"], url)
' "$list" "$hits" | while read -r name ver url; do
    dest="$out/gate/$name.json"
    [ -s "$dest" ] && continue
    if ! nice -n 19 ionice -c3 curl -sS --fail --limit-rate 40M --retry 3 "$url" \
        | nice -n 19 zstd -dc \
        | nice -n 19 python3 -I "$tools/gate_tar.py" "$src" "$name" "$ver" "${SPOOL:-${TMPDIR:-/tmp}/baked-paths-spool}" > "$dest" 2>> "$out/gate.log"; then
        echo "FAILED $name $ver" >> "$out/gate.log"
        rm -f "$dest"
    fi
done
echo "GATE SWEEP DONE" >> "$out/gate.log"
