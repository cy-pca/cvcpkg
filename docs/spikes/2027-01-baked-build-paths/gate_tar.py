"""Run cvcpkg.baked_paths' per-file scan over a tar stream on stdin.

Usage: zstd -dc b.tar.zst | python3 -I gate_tar.py SRC_DIR NAME VERSION SPOOL > out.json

Each member holding b"cvcpkg-" is spooled to SPOOL under its own basename
(the gate reads suffixes), scanned, and deleted.  Prints one JSON object:
hits (after HARMLESS_FILES), allowed files, exempt counts.
"""

import json
import os
import sys
import tarfile

src, name, version, spool = sys.argv[1:5]
sys.path.insert(0, src)
from pathlib import Path  # noqa: E402

from cvcpkg import baked_paths as bp  # noqa: E402
from cvcpkg import linkage as lk  # noqa: E402

dirs = bp.BuildDirs()
pattern = bp._pattern(dirs)
out = {"pkg": name, "ver": version, "hits": [], "allowed": {}, "exempt": {}, "files": 0, "live_rpath": []}
os.makedirs(spool, exist_ok=True)
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|*") as tf:
    for ti in tf:
        if not ti.isreg():
            continue
        out["files"] += 1
        rel = ti.name.lstrip("./")
        if rel.startswith("src/") or rel.startswith("share/libcvc-deps/"):
            # src/: not read by the gate; share/libcvc-deps/: manifest and
            # recipe copy, written after the gate runs.
            continue
        f = tf.extractfile(ti)
        data = f.read()
        if b"cvcpkg-" not in data:
            continue
        p = Path(spool) / os.path.basename(rel)
        p.write_bytes(data)
        try:
            hits, exempt = bp.scan_file(p, rel, dirs, pattern)
            link = lk.read_linkage(p) if data[:4] == b"\x7fELF" else None
            if link is not None:
                bad = [e for e in link.rpaths if lk.builder_path_reason(e, (), _roots=())]
                if bad:
                    out["live_rpath"].append({"file": rel, "rpaths": bad})
        finally:
            p.unlink()
        for r in exempt:
            out["exempt"][r] = out["exempt"].get(r, 0) + 1
        if not hits:
            continue
        g = bp._matching_glob(rel, bp.HARMLESS_FILES)
        if g:
            out["allowed"].setdefault(g, []).append(rel)
            continue
        out["hits"] += [
            {"file": h.rel, "token": h.token, "category": h.category, "where": h.where}
            for h in hits
        ]
print(json.dumps(out))
