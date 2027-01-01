"""List gate hits outside .pyc/.la, one line per (file, path tail).

python3 -I detail.py GATE_DIR [MAX_PER_PKG] [--all]
"""

import glob
import json
import os
import sys

gate = sys.argv[1]
cap = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 8
everything = "--all" in sys.argv


def tail(t):
    if "/install/" in t:
        return t.split("/install/", 1)[1]
    if t.endswith("/install"):
        return "<install>"
    if "cvcpkg-prefix-" in t:
        return "DEPS:" + t.split("cvcpkg-prefix-", 1)[1].split("/", 1)[-1]
    return "TREE:" + t[-70:]


for f in sorted(glob.glob(os.path.join(gate, "*.json"))):
    if not os.path.getsize(f):
        continue
    d = json.load(open(f))
    hs = [h for h in d["hits"] if everything or not h["file"].endswith((".pyc", ".la"))]
    if not hs:
        continue
    seen = set()
    out = []
    for h in hs:
        k = (h["file"], tail(h["token"]))
        if k in seen:
            continue
        seen.add(k)
        out.append(f"    {h['file']} [{h['category']}|{h['where']}] {k[1][:110]}")
    print(d["pkg"], d["ver"], len(out))
    print("\n".join(out[:cap]))
