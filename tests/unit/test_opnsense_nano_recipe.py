"""recipes/opnsense-nano: the catalog's view of the source must be the one build.sh checks.

opnsense-nano exists so an audit can match its file to the sha256 Deciso
publishes.  recipe.yaml's ``source`` block is what the catalog and the recipe
viewer show; build.sh's pins are what the build enforces.  These tests keep the
two from drifting apart, and keep both naming the release the recipe ships.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

RECIPE = Path(__file__).resolve().parents[2] / "recipes" / "opnsense-nano"


def _build() -> str:
    return (RECIPE / "build.sh").read_text(encoding="utf-8")


def _pin(name: str) -> str:
    match = re.search(rf"^{name}=(\S+)$", _build(), re.M)
    assert match, f"build.sh has no {name}= pin"
    return match.group(1)


def test_recipe_validates():
    from cvcpkg.validation import validate_recipe_dir

    assert validate_recipe_dir(RECIPE) == []


def test_declared_source_is_the_pinned_file():
    doc = yaml.safe_load((RECIPE / "recipe.yaml").read_text(encoding="utf-8"))
    version = doc["recipe"]["upstream_version"]
    assert _pin("OPNSENSE_VERSION") == version
    assert doc["source"]["sha256"] == _pin("BZ2_SHA256")
    assert doc["source"]["url"] == (
        f"https://pkg.opnsense.org/releases/{version}/OPNsense-{version}-nano-amd64.img.bz2"
    )


def test_committed_key_is_the_pinned_key():
    key = RECIPE / "OPNsense-26.7.pub"
    assert hashlib.sha256(key.read_bytes()).hexdigest() == _pin("PUBKEY_SHA256")


def test_package_ships_only_its_own_directories():
    doc = yaml.safe_load((RECIPE / "recipe.yaml").read_text(encoding="utf-8"))
    assert doc["package"]["files"] == ["share/opnsense-nano/", "share/licenses/opnsense-nano/"]
