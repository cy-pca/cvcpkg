"""Summarize gate_sweep output: python3 -I summarize.py GATE_DIR [--detail]"""

import collections
import glob
import json
import os
import sys

gate = sys.argv[1]
detail = "--detail" in sys.argv
rows = []
for f in sorted(glob.glob(os.path.join(gate, "*.json"))):
    if os.path.getsize(f) == 0:
        continue
    rows.append(json.load(open(f)))
fail = [d for d in rows if d["hits"]]
cats = collections.Counter()
ex = collections.Counter()
for d in rows:
    for k, v in d["exempt"].items():
        ex[k.split(" ", 1)[1] if k.endswith(".rodata") else k] += v
    cats.update({h["category"] for h in d["hits"]})
print(f"scanned {len(rows)}, would fail {len(fail)}")
print("packages per category:", dict(cats))
print("exempt:", ex.most_common(15))
live = [(d["pkg"], d["live_rpath"]) for d in rows if d["live_rpath"]]
print("live builder RUNPATH:", [(p, [x["file"] for x in l]) for p, l in live])
for d in fail:
    c = collections.Counter(h["category"] for h in d["hits"])
    files = sorted({h["file"] for h in d["hits"]})
    print(f"\n{d['pkg']} {d['ver']}: {dict(c)} in {len(files)} file(s)")
    if detail:
        seen = set()
        for h in d["hits"]:
            tail = h["token"].split("/install/", 1)[-1] if "/install/" in h["token"] else h["token"][-90:]
            key = (h["file"], h["category"], tail)
            if key in seen:
                continue
            seen.add(key)
            print(f"   {h['file']} [{h['category']}; {h['where']}] ...{tail[:110]}")
