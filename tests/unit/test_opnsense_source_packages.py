"""tools/opnsense_source_packages.py: OPNsense's sources as cvcpkg packages, for audits.

The generator turns an inventory of an OPNsense release build (its repositories' commits and
every port's distinfo files) into recipes.  These tests pin what an audit relies on: every
port with source files gets a package, ports that share files share one, the names cannot
collide with cvcpkg's own -src packages, the licences are SPDX, and everything it writes
passes `cvcpkg validate`.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "opnsense_inventory_small.json"


def _tool():
    spec = importlib.util.spec_from_file_location(
        "opnsense_source_packages", REPO / "tools" / "opnsense_source_packages.py"
    )
    mod = importlib.util.module_from_spec(spec)
    # Registered first: its dataclass resolves annotations through sys.modules.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def generated(tmp_path):
    recipes = tmp_path / "recipes"
    shutil.copytree(REPO / "recipes" / "_common", recipes / "_common")
    assert _tool().main(["--inventory", str(FIXTURE), "--recipes-dir", str(recipes)]) == 0
    return recipes


def _recipe(recipes: Path, name: str) -> dict:
    return yaml.safe_load((recipes / name / "recipe.yaml").read_text(encoding="utf-8"))


def test_one_package_per_repository_and_per_source_set(generated):
    names = sorted(p.name for p in generated.iterdir() if p.name != "_common")
    assert names == [
        "opnsense-core-src",
        "opnsense-p5-net-ssleay-src",
        "opnsense-php85-src",
        "opnsense-ports-src",
        "opnsense-py-setuptools-src",
        "opnsense-sources",
    ]


def test_ports_sharing_files_share_the_owners_package(generated):
    # php85-xml and php85-zlib build from lang/php85's tarball, so they add no package of
    # their own -- and the package is named after lang/php85 even though
    # archivers/php85-zlib sorts first.
    notes = _recipe(generated, "opnsense-php85-src")["notes"]
    assert "archivers/php85-zlib, lang/php85, textproc/php85-xml" in notes
    assert not (generated / "opnsense-php85-xml-src").exists()
    assert not (generated / "opnsense-php85-zlib-src").exists()


def test_a_port_with_no_source_files_gets_no_package(generated):
    assert not (generated / "opnsense-cpustats-src").exists()


def test_distfiles_are_listed_with_their_distinfo_pins(generated):
    rows = [
        ln.split("\t")
        for ln in (generated / "opnsense-php85-src" / "distfiles.tsv").read_text().splitlines()
        if ln and not ln.startswith("#")
    ]
    assert rows == [
        [
            "php-8.5.8.tar.xz",
            "1" * 64,
            "13000000",
            "https://www.php.net/distributions/php-8.5.8.tar.xz",
            "https://distcache.freebsd.org/ports-distfiles/php-8.5.8.tar.xz",
        ]
    ]


def test_licences_are_spdx(generated):
    assert _recipe(generated, "opnsense-php85-src")["recipe"]["license"] == "PHP-3.01"
    assert (
        _recipe(generated, "opnsense-p5-net-ssleay-src")["recipe"]["license"]
        == "Artistic-1.0 OR GPL-1.0-or-later"
    )


def test_build_only_ports_say_so(generated):
    assert "Build-only" in _recipe(generated, "opnsense-py-setuptools-src")["recipe"]["description"]


def test_the_meta_package_pins_every_member(generated):
    runtime = _recipe(generated, "opnsense-sources")["depends"]["runtime"]
    assert {d["name"]: d["version"] for d in runtime} == {
        "opnsense-core-src": "26.7",
        "opnsense-p5-net-ssleay-src": "1.94",
        "opnsense-php85-src": "8.5.8",
        "opnsense-ports-src": "26.7",
        "opnsense-py-setuptools-src": "80.9.0",
    }


def test_everything_generated_validates(generated):
    from cvcpkg.validation import validate_recipe_dir

    for recipe in sorted(generated.iterdir()):
        if recipe.name != "_common":
            assert validate_recipe_dir(recipe) == [], recipe.name


def test_check_mode_reports_drift_and_writes_nothing(generated):
    tool = _tool()
    args = ["--inventory", str(FIXTURE), "--recipes-dir", str(generated), "--check"]
    assert tool.main(args) == 0
    (generated / "opnsense-php85-src" / "distfiles.tsv").write_text("stale\n")
    assert tool.main(args) == 1
    assert (generated / "opnsense-php85-src" / "distfiles.tsv").read_text() == "stale\n"


@pytest.mark.parametrize(
    ("portversion", "expected"),
    [("3.5.7", "3.5.7"), ("20260122", "20260122"), ("2.0.0b1", "2.0.0-b1"), ("1.2rc3", "1.2-rc3")],
)
def test_port_versions_become_semver(portversion, expected):
    assert _tool().cvc_version(portversion) == expected


def test_a_name_clash_is_spelled_out():
    tool = _tool()
    inv = json.loads(FIXTURE.read_text())
    setuptools = next(p for p in inv["ports"] if p["origin"] == "devel/py-setuptools")
    clash = dict(setuptools, origin="www/py-setuptools", pkgname="py-setuptools-www")
    clash["distfiles"] = [dict(clash["distfiles"][0], sha256="4" * 64, path="other.tar.gz")]
    names = {g.name for g in tool.group_ports([setuptools, clash])}
    assert names == {"opnsense-devel-py-setuptools-src", "opnsense-www-py-setuptools-src"}
