# Spike record (docs/spikes/2026-12-infrastructure.md), not a supported tool.
# Usage: python3 make_catalog.py <archives-dir> <base-url> <cvcpkg.org catalog.json> <out.json>
"""Write a cvcpkg catalog (JSON) for a directory of bundle archives.

Rows for archives packed here come from the manifest inside each archive;
rows for archives downloaded from cvcpkg.org are copied from its catalog.
archive_url is <base>/<file>.  A <file>.sig beside an archive fills in
signature and key_fingerprint.
"""
import hashlib, io, json, sys, tarfile
from pathlib import Path
import yaml

arch_dir, base, upstream_catalog, out = Path(sys.argv[1]), sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4]
up = json.load(open(upstream_catalog))["bundles"]
rows = []
for f in sorted(arch_dir.iterdir()):
    if not f.name.endswith((".tar.gz", ".tar.zst")):
        continue
    sha = hashlib.sha256(f.read_bytes()).hexdigest()
    if f.name.endswith(".tar.gz"):
        with tarfile.open(f) as t:
            m = next(x for x in t.getmembers() if x.name.endswith("/manifest.yaml") and x.name.startswith("share/libcvc-deps/"))
            man = yaml.safe_load(t.extractfile(m).read())
        b = man["bundle"]
        row = {
            "name": b["name"], "version": b["version"], "platform": b["platform"], "arch": b["arch"],
            "build_type": b["build_type"], "link": b["link"],
            "required_deps": man.get("dependencies", {}).get("required", []) or [],
            "provides": [], "conflicts": [], "requires_capabilities": [],
            "license": man["meta"].get("license", ""), "description": man["meta"].get("description", ""),
            "recipe_version": man["meta"].get("recipe_sha256", ""),
            "published_at": man["meta"]["built_at"], "published_by": "kti-spike-local",
        }
    else:
        cand = [r for r in up if r["archive_url"].endswith("/" + f.name) and r["sha256"] == sha]
        if not cand:
            sys.exit(f"{f.name}: no cvcpkg.org row with sha256 {sha}")
        row = dict(cand[0])
    row.update({"sha256": sha, "size_bytes": f.stat().st_size, "archive_url": f"{base}/{f.name}",
                "yanked": False, "signature": "", "key_fingerprint": ""})
    sig = f.with_name(f.name + ".sig")
    if sig.exists():
        s = yaml.safe_load(sig.read_text())
        row["signature"], row["key_fingerprint"] = s["signature"], s["key_fingerprint"]
    rows.append(row)
json.dump({"schema_version": 1, "revision": 1, "bundles": rows}, open(out, "w"), indent=1)
print(f"{out}: {len(rows)} rows")
