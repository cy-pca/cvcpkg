#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC
"""Generate cvcpkg source packages for every source an OPNsense release image is built from.

usage: tools/opnsense_source_packages.py --inventory INVENTORY.json [--recipes-dir recipes]
                                         [--check]

An audit of an OPNsense image (opnsense-nano, opnsense-image) has to be able to reach every
source file that went into it.  The inventory (see docs/opnsense-sources.md for how it is made,
on a FreeBSD build host running opnsense/tools) lists:

* ``repos``: the OPNsense project's own repositories at the release's commits (core, src,
  ports, plugins, tools), each with the sha256 and size of GitHub's archive of that commit;
* ``ports``: every port the release build compiled, run-time and build-only alike, with the
  files its distinfo pins (path, sha256, size) and the URLs they are fetched from.

This writes one recipe per repository (``opnsense-<repo>-src``: the archive unpacked at
``src/<name>/``, like every other cvcpkg source package) and one per distinct set of port
source files (``opnsense-<port>-src``: the files themselves, NOT unpacked, at
``src/<name>/<path>``, each checked against its distinfo sha256 by
recipes/_common/opnsense-distfiles.sh), plus ``opnsense-sources``, a meta-package whose
run-time dependencies are all of them, so ``cvcpkg install opnsense-sources`` fetches the
release's whole source set.

Ports that build from the same files (lang/php85 and its php85-* extensions) share one
package, named after the port whose distinfo lists them.  Names are prefixed ``opnsense-`` so
nothing outside this set resolves to them (cvcpkg's own ``openssl-src`` and friends stay
separate).  A rerun with a changed inventory rewrites the generated files; --check reports
what would change and exits 1 if anything would.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

GENERATOR = "tools/opnsense_source_packages.py"
META = "opnsense-sources"

#: FreeBSD ports' LICENSE names -> SPDX identifiers.  Anything else becomes a
#: LicenseRef- naming the ports framework's own term, rather than a guess.
SPDX = {
    "APACHE10": "Apache-1.0",
    "APACHE11": "Apache-1.1",
    "APACHE20": "Apache-2.0",
    "ART10": "Artistic-1.0",
    "ART20": "Artistic-2.0",
    "BSD0CLAUSE": "0BSD",
    "BSD2CLAUSE": "BSD-2-Clause",
    "BSD3CLAUSE": "BSD-3-Clause",
    "BSD4CLAUSE": "BSD-4-Clause",
    "BSL": "BSL-1.0",
    "CC0-1.0": "CC0-1.0",
    "CDDL": "CDDL-1.0",
    "EPL": "EPL-1.0",
    "GPLv1": "GPL-1.0-only",
    "GPLv1+": "GPL-1.0-or-later",
    "GPLv2": "GPL-2.0-only",
    "GPLv2+": "GPL-2.0-or-later",
    "GPLv3": "GPL-3.0-only",
    "GPLv3+": "GPL-3.0-or-later",
    "GPLv3RLE": "GPL-3.0-only WITH GCC-exception-3.1",
    "ISCL": "ISC",
    "LGPL20": "LGPL-2.0-only",
    "LGPL20+": "LGPL-2.0-or-later",
    "LGPL21": "LGPL-2.1-only",
    "LGPL21+": "LGPL-2.1-or-later",
    "LGPL3": "LGPL-3.0-only",
    "LGPL3+": "LGPL-3.0-or-later",
    "MIT": "MIT",
    "MPL10": "MPL-1.0",
    "MPL11": "MPL-1.1",
    "MPL20": "MPL-2.0",
    "OpenSSL": "OpenSSL",
    "OFL11": "OFL-1.1",
    "PHP202": "PHP-3.0",
    "PHP30": "PHP-3.0",
    "PHP301": "PHP-3.01",
    "PSFL": "PSF-2.0",
    "PostgreSQL": "PostgreSQL",
    "RUBY": "Ruby",
    "UNLICENSE": "Unlicense",
    "WTFPL": "WTFPL",
    "ZLIB": "Zlib",
    "ZPL21": "ZPL-2.1",
}


def spdx(names: list[str], comb: str) -> str:
    """The SPDX expression for a port's LICENSE list and LICENSE_COMB."""
    ids = []
    for name in names:
        ident = SPDX.get(name) or "LicenseRef-FreeBSD-" + re.sub(r"[^A-Za-z0-9.-]", "-", name)
        ids.append(f"({ident})" if " " in ident else ident)
    if not ids:
        return "LicenseRef-FreeBSD-unspecified"
    if len(ids) == 1:
        return ids[0].strip("()")
    return (" OR " if comb == "dual" else " AND ").join(ids)


def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


def cvc_version(portversion: str) -> str:
    """A port's PORTVERSION as cvcpkg SemVer.  Most are already; a prerelease suffix is not."""
    from cvcpkg.semver import Version

    candidates = [
        portversion,
        re.sub(r"^(\d+(?:\.\d+)*)[._-]?([A-Za-z][A-Za-z0-9.]*)$", r"\1-\2", portversion),
        "0.0.0-" + re.sub(r"[^0-9A-Za-z.-]+", "-", portversion).strip("-."),
    ]
    for candidate in candidates:
        try:
            Version.parse(candidate + "+cvc.1")
            return candidate
        except ValueError:
            continue
    raise ValueError(f"cannot express PORTVERSION {portversion!r} as SemVer")


@dataclass
class Group:
    """One source package: a distinct set of files, and every port that builds from it."""

    owner: str
    files: list[dict]
    ports: list[dict] = field(default_factory=list)
    name: str = ""

    @property
    def owner_port(self) -> dict:
        for port in self.ports:
            if port["origin"] == self.owner:
                return port
        return self.ports[0]


def group_ports(ports: list[dict]) -> list[Group]:
    groups: dict[tuple, Group] = {}
    for port in ports:
        if not port.get("distfiles"):
            continue
        key = tuple(sorted((f["path"], f["sha256"]) for f in port["distfiles"]))
        group = groups.setdefault(key, Group(owner="", files=port["distfiles"]))
        group.ports.append(port)
    for group in groups.values():
        # Named after the port whose distinfo lists the files (lang/php85 for every php85-*
        # extension), whichever member happens to sort first.
        owners = [p.get("distinfo_origin") or p["origin"] for p in group.ports]
        group.owner = max(sorted(set(owners)), key=owners.count)
        # Each file's URLs: the owner's first, then any other member's it lacks.
        members = [group.owner_port] + [p for p in group.ports if p is not group.owner_port]
        files = {f["path"]: dict(f, urls=list(f["urls"])) for f in group.owner_port["distfiles"]}
        for port in members[1:]:
            for f in port["distfiles"]:
                urls = files[f["path"]]["urls"]
                urls.extend(u for u in f["urls"] if u not in urls)
        group.files = list(files.values())
    result = sorted(groups.values(), key=lambda g: g.owner)
    taken: dict[str, list[Group]] = defaultdict(list)
    for group in result:
        taken[slug(group.owner.split("/")[1])].append(group)
    for base, members in taken.items():
        if len(members) == 1:
            members[0].name = f"opnsense-{base}-src"
            continue
        # Same port name in two categories, or one port at two versions: spell out the rest.
        for group in members:
            version = slug(cvc_version(group.owner_port["portversion"]))
            name = f"opnsense-{slug(group.owner.replace('/', '-'))}-src"
            if sum(g.owner == group.owner for g in members) > 1:
                name = f"opnsense-{slug(group.owner.replace('/', '-'))}-{version}-src"
            group.name = name
    return result


def _yaml_str(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _folded(text: str, indent: str = "    ", width: int = 96) -> str:
    words, lines, line = text.split(), [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return "\n".join(indent + ln for ln in lines)


BUILD_DISTFILES = """\
#!/usr/bin/env bash
# recipes/{name}/build.sh: stage {what}'s upstream source files unmodified at src/{name}/,
# each checked against distfiles.tsv (the port's distinfo).  Generated by {gen}.
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/opnsense-distfiles.sh"
cvc_opnsense_distfiles
"""

BUILD_TREE = """\
#!/usr/bin/env bash
# recipes/{name}/build.sh: stage {what} at src/{name}/ (a source package: see
# docs/source-recipes.md).  Generated by {gen}.
set -euo pipefail
# shellcheck disable=SC1091
. "$(dirname "$0")/../_common/stage-source.sh"
cvc_stage_source
"""

HEADER = """\
schema_version: 1
recipe:
  name: {name}
  upstream_version: {version}
  cvc_revision: 1
  maintainer: "cvcpkg group"
  maintainer_email: "info@cvcpkg.org"
  maintainer_url: "https://cvcpkg.org"
  homepage: {homepage}
  license: {license}
  tags: [source, opnsense]
  description: >-
{description}
"""

TAIL = """\
patches: []

depends:
  build: []
  runtime: []
  host_tools: []

build:
  build_type_independent: true
  matrix:
    - platform: any
      script: build.sh

package:
  files:
    - src/{name}/
"""


def render_port(group: Group, inv: dict) -> dict[str, str]:
    release = inv["release"]
    ports_commit = inv["repos"]["ports"]["commit"]
    owner = group.owner_port
    version = cvc_version(owner["portversion"])
    files = sorted(group.files, key=lambda f: f["path"])
    built = sorted({f"{p['pkgname']} {p['pkgversion']}" for p in group.ports})
    in_image = sorted(
        {f"{p['pkgname']} {p['pkgversion']}" for p in group.ports if p.get("in_image")}
    )
    origins = sorted({p["origin"] for p in group.ports})
    total = sum(int(f["size"]) for f in files)
    file_names = ", ".join(f["path"] for f in files[:4]) + (
        f" and {len(files) - 4} more" if len(files) > 4 else ""
    )
    use = (
        f"In the OPNsense {release} image as {', '.join(in_image)}."
        if in_image
        else (
            f"Build-only: OPNsense {release} needs it to build the image's packages, "
            "and it is not in the image."
        )
    )
    description = (
        f"The upstream source files of {owner['pkgname']} {owner['portversion']} as "
        f"OPNsense {release} builds it (opnsense/ports {group.owner} at {ports_commit[:8]}): "
        f"{file_names}; {len(files)} file(s), {total:,} bytes, unmodified and checked against "
        f"the sha256 in the port's distinfo, staged at src/{group.name}/. {use} "
        f"Part of {META}; generated by {GENERATOR}."
    )
    head = HEADER.format(
        name=group.name,
        version=_yaml_str(version),
        homepage=_yaml_str(
            owner.get("www")
            or f"https://github.com/opnsense/ports/tree/{ports_commit}/{group.owner}"
        ),
        license=_yaml_str(spdx(owner.get("license", []), owner.get("license_comb", ""))),
        description=_folded(description),
    )
    first = files[0]
    source = (
        "source:\n"
        "  # The files and their URLs are in distfiles.tsv; build.sh fetches and checks them\n"
        "  # (prebuilt: cvcpkg fetches nothing itself).  url and sha256 name the first file.\n"
        "  type: prebuilt\n"
        f"  url: {_yaml_str(first['urls'][0])}\n"
        f"  sha256: {_yaml_str(first['sha256'])}\n\n"
    )
    notes = (
        "\nnotes: |-\n"
        f"  OPNsense {release}, opnsense/ports at {ports_commit}.\n"
        f"  distinfo: {group.owner}/distinfo.\n"
        f"  Ports built from these files: {', '.join(origins)}.\n"
        f"  Packages built: {', '.join(built)}.\n"
        f"  In the {release} nano image: {', '.join(in_image) or 'none (build-only)'}.\n"
        "  Files, sha256, sizes and URLs: distfiles.tsv and PROVENANCE.md, both also installed.\n"
    )
    recipe = head + "\n" + source + TAIL.format(name=group.name) + notes
    tree = f"https://github.com/opnsense/ports/tree/{ports_commit}/{group.owner}"
    tsv = (
        "# path\tsha256\tsize\turls... (tab-separated; generated by "
        + GENERATOR
        + ")\n"
        + "".join(
            "\t".join([f["path"], f["sha256"], str(f["size"]), *f["urls"]]) + "\n" for f in files
        )
    )
    rows = "".join(f"| `{f['path']}` | `{f['sha256']}` | {int(f['size']):,} |\n" for f in files)
    prov = (
        f"# {group.name}: provenance\n\n"
        f"The upstream source files of `{group.owner}` as OPNsense {release} builds it: "
        f"[opnsense/ports]({tree}) "
        f"at `{ports_commit}`, whose `distinfo` pins each file below by sha256 and size. "
        "The files are unmodified; the build fetched each from the first URL in distfiles.tsv that "
        "gave those exact bytes.\n\n"
        "| File | sha256 | Bytes |\n|---|---|---|\n" + rows + "\n"
        f"Ports built from these files: {', '.join(f'`{o}`' for o in origins)}.\n\n"
        f"Packages: {', '.join(built)}. In the OPNsense {release} nano image: "
        f"{', '.join(in_image) or 'none; build-only'}.\n\n"
        "Check them: `sha256sum` each file against the table, or against the port's distinfo "
        "at that commit. The port's Makefile and the patches it applies are in "
        "opnsense-ports-src.\n"
    )
    build = BUILD_DISTFILES.format(name=group.name, what=group.owner, gen=GENERATOR)
    return {"recipe.yaml": recipe, "distfiles.tsv": tsv, "PROVENANCE.md": prov, "build.sh": build}


REPO_TEXT = {
    "core": "OPNsense's own code (the opnsense package: GUI, configd, scripts)",
    "src": "OPNsense's FreeBSD base system and kernel (opnsense/src)",
    "ports": "OPNsense's ports tree: every port's Makefile, distinfo and patches",
    "plugins": "OPNsense's plugins",
    "tools": "OPNsense's build system, opnsense/tools, with config/{release}/",
}


def render_repo(repo: str, info: dict, inv: dict) -> dict[str, str]:
    release = inv["release"]
    name = f"opnsense-{repo}-src"
    commit = info["commit"]
    what = REPO_TEXT[repo].format(release=release)
    description = (
        f"{what} at OPNsense {release}'s commit {commit}, the {release} tag of "
        f"github.com/opnsense/{repo}: GitHub's archive of that commit "
        f"({int(info['size']):,} bytes, sha256 {info['sha256']}), unpacked at src/{name}/. "
        f"Part of {META}; generated by {GENERATOR}."
    )
    head = HEADER.format(
        name=name,
        version=_yaml_str(release),
        homepage=_yaml_str(f"https://github.com/opnsense/{repo}"),
        license=_yaml_str(info.get("license", "BSD-2-Clause")),
        description=_folded(description),
    )
    source = (
        "source:\n"
        f"  # GitHub's archive of the {release} tag's commit (tags move; the commit and the\n"
        "  # sha256 do not), a tarball rather than type: git, as other GitHub sources here are.\n"
        "  type: tarball\n"
        f"  url: {_yaml_str(f'https://github.com/opnsense/{repo}/archive/{commit}.tar.gz')}\n"
        f"  sha256: {_yaml_str(info['sha256'])}\n"
        "  strip_components: 1\n\n"
    )
    notes = (
        f"\nnotes: |-\n  OPNsense {release}: github.com/opnsense/{repo} tag {release} = {commit}.\n"
    )
    build = BUILD_TREE.format(name=name, what=f"opnsense/{repo} at {commit}", gen=GENERATOR)
    return {"recipe.yaml": head + "\n" + source + TAIL.format(name=name) + notes, "build.sh": build}


def render_meta(names: list[tuple[str, str]], inv: dict) -> dict[str, str]:
    release = inv["release"]
    description = (
        f"Every source OPNsense {release} is built from, as cvcpkg packages: the OPNsense "
        f"repositories at the release's commits and the upstream files of every port the release "
        f"build compiles ({len(names)} packages). Installing it fetches them all, for an audit of "
        f"opnsense-nano or opnsense-image. Generated by {GENERATOR}."
    )
    head = HEADER.format(
        name=META,
        version=_yaml_str(release),
        homepage=_yaml_str("https://opnsense.org/"),
        license=_yaml_str("BSD-2-Clause"),
        description=_folded(description),
    )
    runtime = "".join(f"    - {{name: {n}, version: {_yaml_str(v)}}}\n" for n, v in sorted(names))
    body = (
        "\nsource:\n  type: none\n\npatches: []\n\ndepends:\n  build: []\n  runtime:\n"
        + runtime
        + "  host_tools: []\n\nbuild:\n  build_type_independent: true\n  matrix:\n"
        "    - platform: any\n      script: build.sh\n\npackage:\n  files:\n"
        f"    - share/doc/{META}/\n"
    )
    build = (
        "#!/usr/bin/env bash\n"
        f"# recipes/{META}/build.sh: a meta-package; it installs only the list of what it\n"
        "# pulls in.\n"
        f"# Generated by {GENERATOR}.\n"
        "set -euo pipefail\n"
        f': "${{CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}}"\n'
        f'mkdir -p "${{CVC_INSTALL_DIR}}/share/doc/{META}"\n'
        f'install -m 0644 "$(dirname "$0")/SOURCES.md" \\\n'
        f'    "${{CVC_INSTALL_DIR}}/share/doc/{META}/SOURCES.md"\n'
    )
    listing = f"# {META} {release}\n\n| Package | Version |\n|---|---|\n" + "".join(
        f"| {n} | {v} |\n" for n, v in sorted(names)
    )
    return {"recipe.yaml": head + body, "build.sh": build, "SOURCES.md": listing}


def generate(inv: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    members: list[tuple[str, str]] = []
    for repo, info in sorted(inv["repos"].items()):
        out[f"opnsense-{repo}-src"] = render_repo(repo, info, inv)
        members.append((f"opnsense-{repo}-src", inv["release"]))
    for group in group_ports(inv["ports"]):
        files = render_port(group, inv)
        out[group.name] = files
        members.append((group.name, cvc_version(group.owner_port["portversion"])))
    out[META] = render_meta(members, inv)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--inventory", required=True, type=Path)
    ap.add_argument("--recipes-dir", type=Path, default=REPO / "recipes")
    ap.add_argument("--check", action="store_true", help="report changes, write nothing")
    args = ap.parse_args(argv)

    inv = json.loads(args.inventory.read_text(encoding="utf-8"))
    recipes = generate(inv)
    changed = []
    for name, files in sorted(recipes.items()):
        for fname, text in files.items():
            path = args.recipes_dir / name / fname
            old = path.read_text(encoding="utf-8") if path.is_file() else None
            if old == text:
                continue
            changed.append(path)
            if not args.check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                if fname == "build.sh":
                    path.chmod(0o755)
    repo_names = {f"opnsense-{r}-src" for r in inv["repos"]}
    ports = sum(1 for n in recipes if n != META and n not in repo_names)
    print(
        f"{len(recipes)} recipes ({len(inv['repos'])} repositories, {ports} port source sets, "
        f"1 meta); {len(changed)} file(s) {'would change' if args.check else 'written'}"
    )
    return 1 if (args.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
