#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC
"""Turn the build VM's inventory into the generator's inventory JSON.

Usage: python3 -I build_inventory.py <vminv dir> <image inventory.json> <repo sums.tsv> <out.json>

<vminv dir> is /root/build/inv from the build VM (03-inventory.sh): closure.txt, ports.tsv,
distinfo/<key>, urls/<key>.  <image inventory.json> is the package list read off the nano
image; <repo sums.tsv> the five repositories' archive sha256 and size.
"""

import json
import os
import re
import sys
from pathlib import Path

vminv, image_inv, sums_tsv, out = sys.argv[1:5]
# Optional: per-distfile fixes for upstream drift that only a human could establish (see
# overrides-<release>.json and docs/opnsense-sources.md).
overrides = json.loads(Path(sys.argv[5]).read_text()) if len(sys.argv) > 5 else {}
vminv = Path(vminv)

image = json.loads(Path(image_inv).read_text())
in_image = {(p["origin"], p["name"]): p["version"] for p in image["packages"]}
image_origins = {p["origin"] for p in image["packages"]}

repos = {}
for line in Path(sums_tsv).read_text().splitlines(keepends=True):
    repo, commit, sha, size = line.rstrip("\n").split("\t")
    repos[repo] = {"commit": commit, "sha256": sha, "size": int(size), "license": "BSD-2-Clause"}
# opnsense/src is FreeBSD: mostly BSD-2-Clause, with other licences inside; say so honestly.
repos["src"]["license"] = "BSD-2-Clause AND LicenseRef-FreeBSD-src-other"

ports = []
unmatched = []
rows = [ln.split("\t") for ln in (vminv / "ports.tsv").read_text().splitlines()][1:]
for row in rows:
    row += [""] * (11 - len(row))
    origin, flavor, pkgname, portversion, lic, comb, www, distinfo_file, subdir = row[:9]
    key = origin.replace("/", "_") + (f"@{flavor}" if flavor else "")
    name, _, pkgversion = pkgname.rpartition("-")
    owner = ""
    # A slave port's DISTINFO_FILE is relative to its own directory
    # (.../archivers/php85-zlib/../../lang/php85/distinfo): normalise it first.
    m = re.match(r"^/usr/ports/([^/]+/[^/]+)/distinfo$", os.path.normpath(distinfo_file or "/"))
    if m:
        owner = m.group(1)
    files = []
    di = vminv / "distinfo" / key
    urls = (vminv / "urls" / key).read_text().split() if (vminv / "urls" / key).exists() else []
    if di.exists():
        text = di.read_text()
        sums = re.findall(r"^SHA256 \((.+?)\) = ([0-9a-f]{64})$", text, re.M)
        sizes = dict(re.findall(r"^SIZE \((.+?)\) = (\d+)$", text, re.M))
        for path, sha in sums:
            base = path.rsplit("/", 1)[-1]
            cands = [u for u in urls if u.split("?dummy=/")[-1].rsplit("/", 1)[-1] == base]
            if not cands:
                # Listed in distinfo but not fetched for amd64 with these options (another
                # arch's bootstrap compiler, a docs tarball with DOCS off): not a build input.
                unmatched.append(f"{origin}: {path}")
                continue
            cands.append(f"https://distcache.freebsd.org/ports-distfiles/{path}")
            seen = []
            for u in cands:
                if u not in seen:
                    seen.append(u)
            entry = {"path": path, "sha256": sha, "size": int(sizes.get(path, 0)), "urls": seen}
            fix = overrides.get(path)
            if fix:
                entry["urls"] = fix.get("prepend_urls", []) + seen
                entry["note"] = fix.get("note", "")
            files.append(entry)
    ports.append(
        {
            "origin": origin,
            "flavor": flavor,
            "pkgname": name,
            "pkgversion": pkgversion,
            "portversion": portversion,
            "license": lic.split(),
            "license_comb": comb,
            "www": (www.split() or [""])[0],
            "distinfo_origin": owner,
            "in_image": (origin, name) in in_image or origin in image_origins,
            "distfiles": files,
        }
    )

inv = {
    "made": {
        "on": "2026-12-22",
        "how": "docs/opnsense-sources.md: tools/opnsense/collect-inventory.sh on a FreeBSD "
        "15.1 host "
        "running opnsense/tools at the release tag, then this script",
        "image_packages_read_from": "the nano image's pkg database, at first boot",
    },
    "release": "26.7",
    "repos": repos,
    "ports": ports,
    "not_fetched_for_amd64": sorted(unmatched),
}
Path(out).write_text(json.dumps(inv, indent=1, sort_keys=True))
paths = {f["path"]: f for p in ports for f in p["distfiles"]}
print(
    f"ports {len(ports)}, in image {sum(p['in_image'] for p in ports)}, "
    f"distinct distfiles {len(paths)}, {sum(f['size'] for f in paths.values()) / 2**30:.2f} GiB, "
    f"distinfo entries not fetched for amd64 (left out): {len(unmatched)}"
)
for u in unmatched[:15]:
    print("  ", u)
