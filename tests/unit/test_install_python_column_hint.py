"""`cvcpkg install <lib>` names the per-interpreter columns of a bare Python library.

A Python library is published once per interpreter, as ``openpyxl-cp311`` /
``-cp312`` / ``-cp313`` / ``-cp313t`` (tools/gen_python_recipes.py), and a
script-less library's columns declare no ``provides: [openpyxl]``, so no package
is named ``openpyxl``.  `cvcpkg install openpyxl` failed with "no bundles found
in catalog for this platform tuple.", which reads like a platform problem.  It
now lists the columns and gives an example command; a name with no columns keeps
the old error.

With ``--fallback-to-source`` the bare name was queued for a source build, so
every catalog bundle was installed before it failed with "no prebuilt binary and
no recipe found for 'openpyxl'"; it now fails first, with the same hint, unless
a recipe has the bare name.  `cvcpkg download openpyxl` failed with the
resolver's "no candidate for 'openpyxl'" and now gives the hint too, with
``cvcpkg download`` examples.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import yaml

from cvcpkg.catalog import catalog_entries
from cvcpkg.cli import main
from cvcpkg.cli._helpers import _python_column_hints
from cvcpkg.manifest import ComponentReq

_INTERPRETERS = ("311", "312", "313", "313t")


def _bundle(name, *, version="1.0+cvc.1", platform="linux", arch="x86_64", deps=()):
    noarch = platform == "any"
    return {
        "name": name,
        "version": version,
        "upstream_version": version.split("+")[0],
        "cvc_revision": 1,
        "platform": platform,
        "arch": arch,
        "build_type": "none" if noarch else "release",
        "link": "none" if noarch else "shared",
        "sha256": f"{name}-{version}-{platform}",
        "size_bytes": 1,
        "archive_url": "",
        "source_release": "",
        "required_deps": [{"name": d} for d in deps],
    }


def _python_catalog(tmp_path: Path, *, python3=True) -> Path:
    bundles = []
    for cp in _INTERPRETERS:
        bundles.append(_bundle(f"python{cp}", version="3.13.3+cvc.1"))
        bundles.append(
            _bundle(
                f"openpyxl-cp{cp}",
                version="3.1.5+cvc.1",
                platform="any",
                arch="noarch",
                deps=[f"python{cp}", f"et-xmlfile-cp{cp}"],
            )
        )
        bundles.append(
            _bundle(
                f"et-xmlfile-cp{cp}",
                version="2.0.0+cvc.1",
                platform="any",
                arch="noarch",
                deps=[f"python{cp}"],
            )
        )
    bundles.append(_bundle("openpyxl-src", version="3.1.5+cvc.1", platform="any", arch="noarch"))
    if python3:
        # The python3 meta: an older revision ran python312, the newest python313.
        bundles.append(_bundle("python3", version="3.12+cvc.1", deps=["python312"]))
        bundles.append(_bundle("python3", version="3.13+cvc.2", deps=["python313"]))
    p = tmp_path / "catalog.yaml"
    p.write_text(yaml.safe_dump({"schema_version": 1, "revision": 1, "bundles": bundles}))
    return p


def _install(tmp_path, cat, *args):
    """Run `cvcpkg install` for linux/x86_64 against *cat*; return (exit code, installed names)."""
    with mock.patch("cvcpkg.installer.install_entry") as inst:
        ret = main(
            [
                "install",
                *args,
                "--catalog",
                str(cat),
                "--prefix",
                str(tmp_path / "prefix"),
                "--platform",
                "linux",
                "--arch",
                "x86_64",
                "--no-fallback-to-source",
            ]
        )
    return ret, sorted(c.args[0].name for c in inst.call_args_list)


def test_bare_library_name_lists_its_columns(tmp_path, capsys):
    ret, installed = _install(tmp_path, _python_catalog(tmp_path), "openpyxl")
    assert ret != 0
    assert installed == []
    err = capsys.readouterr().err
    assert "no bundles found in catalog" not in err
    assert (
        "requested component(s) not found in the catalog for this platform tuple: openpyxl\n" in err
    )
    assert (
        "published once per interpreter as "
        "openpyxl-cp311, openpyxl-cp312, openpyxl-cp313, openpyxl-cp313t;" in err
    )
    assert "openpyxl-src" not in err
    # No interpreter in the prefix: the newest one with the GIL, and python3's.
    assert "    cvcpkg install openpyxl-cp313    (installs python313 with it)" in err
    assert (
        "    cvcpkg install python3 openpyxl-cp313    (for a bare python3, which runs python313)"
        in err
    )
    # No recipe is named openpyxl either, so building from source is no way out.
    assert "--fallback-to-source" not in err


def test_name_matching_nothing_keeps_the_old_error(tmp_path, capsys):
    ret, installed = _install(tmp_path, _python_catalog(tmp_path), "openpyx")
    assert ret != 0
    assert installed == []
    err = capsys.readouterr().err
    assert "no bundles found in catalog for this platform tuple." in err
    assert "Python library" not in err


def test_typo_beside_a_resolved_name_keeps_the_old_error(tmp_path, capsys):
    ret, installed = _install(tmp_path, _python_catalog(tmp_path), "python3", "openpyx")
    assert ret != 0
    assert installed == []
    err = capsys.readouterr().err
    assert (
        "requested component(s) not found in the catalog for this platform tuple: openpyx "
        "(pass --fallback-to-source to build it from source instead)" in err
    )
    assert "Python library" not in err


def test_bare_library_beside_python3_is_explained_and_nothing_installs(tmp_path, capsys):
    ret, installed = _install(tmp_path, _python_catalog(tmp_path), "python3", "openpyxl")
    assert ret != 0
    assert installed == []
    err = capsys.readouterr().err
    assert "not found in the catalog for this platform tuple: openpyxl\n" in err
    assert "cvcpkg install python3 openpyxl-cp313" in err


def test_example_uses_the_interpreter_already_in_the_prefix(tmp_path, capsys):
    with mock.patch(
        "cvcpkg.cli._install._installed_bundles", return_value={"python312": "3.12.10+cvc.25"}
    ):
        ret, _ = _install(tmp_path, _python_catalog(tmp_path), "openpyxl==3.1.5")
    assert ret != 0
    err = capsys.readouterr().err
    assert (
        "    cvcpkg install openpyxl-cp312==3.1.5    (python312 is already in this prefix)" in err
    )
    assert "cvcpkg install python3 openpyxl-cp313==3.1.5" in err


def test_no_python3_meta_no_python3_example(tmp_path, capsys):
    ret, _ = _install(tmp_path, _python_catalog(tmp_path, python3=False), "openpyxl")
    assert ret != 0
    err = capsys.readouterr().err
    assert "cvcpkg install openpyxl-cp313    (installs python313 with it)" in err
    assert "python3 openpyxl" not in err


def test_org_qualified_request_only_counts_that_orgs_columns():
    entries = catalog_entries(
        {"bundles": [{**_bundle("openpyxl-cp312"), "org": "acme"}, _bundle("openpyxl-cp313")]}
    )
    req = ComponentReq(name="openpyxl", org="acme")
    hints = _python_column_hints([req], entries, {"openpyxl": "acme"}, {})
    assert "published once per interpreter as openpyxl-cp312;" in hints["openpyxl"]
    assert "cvcpkg install acme/openpyxl-cp312    (installs python312 with it)" in hints["openpyxl"]
    assert _python_column_hints([req], entries[1:], {"openpyxl": "acme"}, {}) == {}


# ── install --fallback-to-source ────────────────────────────────


def _install_from_source(tmp_path, cat, *args, recipes=()):
    """`cvcpkg install --fallback-to-source` with only *recipes* on the recipe path.

    Returns (exit code, events), events being "install X" / "build X" in order.
    The source build is the real one unless a recipe in *recipes* matches.
    """
    from cvcpkg import installer

    root = tmp_path / "recipes"
    root.mkdir()
    for name in recipes:
        (root / name).mkdir()
        recipe = {
            "schema_version": 1,
            "recipe": {
                "name": name,
                "upstream_version": "1.0.0",
                "cvc_revision": 1,
                "license": "MIT",
            },
            "source": {"type": "none"},
            "depends": {"build": []},
            "build": {"matrix": [{"platform": "linux", "script": "build.sh"}]},
            "package": {"files": ["lib/"]},
        }
        (root / name / "recipe.yaml").write_text(yaml.safe_dump(recipe))
    events: list[str] = []
    real_build = installer.build_from_source_fallback

    def build(name, *a, **kw):
        events.append(f"build {name}")
        if name not in recipes:
            real_build(name, *a, **kw)

    with (
        mock.patch(
            "cvcpkg.installer.install_entry",
            side_effect=lambda entry, *a, **kw: events.append(f"install {entry.name}"),
        ),
        mock.patch("cvcpkg.installer.build_from_source_fallback", side_effect=build),
    ):
        ret = main(
            [
                "install",
                *args,
                "--catalog",
                str(cat),
                "--prefix",
                str(tmp_path / "prefix"),
                "--platform",
                "linux",
                "--arch",
                "x86_64",
                "--recipes-dir",
                str(root),
                "--no-default-recipes",
                "--fallback-to-source",
            ]
        )
    return ret, events


def test_fallback_to_source_names_the_columns_before_installing_anything(tmp_path, capsys):
    ret, events = _install_from_source(tmp_path, _python_catalog(tmp_path), "python3", "openpyxl")
    assert ret != 0
    # Not python3 and python313 first, then the doomed openpyxl build.
    assert events == []
    out, err = capsys.readouterr()
    assert "will be built from source" not in out
    assert "no recipe found" not in err
    assert (
        "requested component(s) not found in the catalog for this platform tuple: openpyxl "
        "(and no recipe has that name, so --fallback-to-source cannot build it)\n" in err
    )
    assert (
        "published once per interpreter as "
        "openpyxl-cp311, openpyxl-cp312, openpyxl-cp313, openpyxl-cp313t;" in err
    )
    assert "    cvcpkg install openpyxl-cp313    (installs python313 with it)" in err
    assert "cvcpkg install python3 openpyxl-cp313" in err


def test_fallback_to_source_alone_says_columns_not_no_bundles(tmp_path, capsys):
    ret, events = _install_from_source(tmp_path, _python_catalog(tmp_path), "openpyxl")
    assert ret != 0
    assert events == []
    err = capsys.readouterr().err
    assert "no bundles found in catalog" not in err
    assert "openpyxl is a Python library" in err


def test_fallback_to_source_still_builds_a_recipe_with_the_bare_name(tmp_path, capsys):
    ret, events = _install_from_source(
        tmp_path, _python_catalog(tmp_path), "openpyxl", recipes=("openpyxl",)
    )
    assert ret == 0
    assert events == ["build openpyxl"]
    assert "Python library" not in capsys.readouterr().err


def test_fallback_to_source_with_a_name_matching_nothing_is_unchanged(tmp_path, capsys):
    ret, events = _install_from_source(tmp_path, _python_catalog(tmp_path), "python3", "openpyx")
    assert ret != 0
    # No columns, so the name is still queued for a source build, after the bundles.
    assert events == ["install python3", "install python313", "build openpyx"]
    err = capsys.readouterr().err
    assert "no prebuilt binary and no recipe found for 'openpyx'" in err
    assert "Python library" not in err


# ── download ────────────────────────────────────────────────────


def _download(tmp_path, cat, *args):
    """Run `cvcpkg download` for linux/x86_64 against *cat*; return (exit code, names)."""

    def fetch(entry, cache_dir):
        archive = tmp_path / "cache" / f"{entry.name}.tar.gz"
        archive.parent.mkdir(exist_ok=True)
        archive.write_bytes(b"")
        return archive

    with mock.patch("cvcpkg.installer.download_bundle", side_effect=fetch) as dl:
        ret = main(
            [
                "download",
                *args,
                "--catalog",
                str(cat),
                "--output-dir",
                str(tmp_path / "out"),
                "--platform",
                "linux",
                "--arch",
                "x86_64",
            ]
        )
    return ret, sorted(c.args[0].name for c in dl.call_args_list)


def test_download_bare_library_name_lists_its_columns(tmp_path, capsys):
    ret, downloaded = _download(tmp_path, _python_catalog(tmp_path), "python3", "openpyxl==3.1.5")
    assert ret != 0
    assert downloaded == []
    err = capsys.readouterr().err
    assert "no candidate for 'openpyxl'" not in err
    assert (
        "requested component(s) not found in the catalog for this platform tuple: openpyxl\n" in err
    )
    assert (
        "published once per interpreter as "
        "openpyxl-cp311, openpyxl-cp312, openpyxl-cp313, openpyxl-cp313t; "
        "no package is named openpyxl itself. Download the column for your interpreter" in err
    )
    assert "    cvcpkg download openpyxl-cp313==3.1.5    (downloads python313 with it)" in err
    assert (
        "    cvcpkg download python3 openpyxl-cp313==3.1.5    "
        "(for a bare python3, which runs python313)" in err
    )
    assert "cvcpkg install" not in err


def test_download_name_matching_nothing_keeps_the_resolver_error(tmp_path, capsys):
    ret, downloaded = _download(tmp_path, _python_catalog(tmp_path), "openpyx")
    assert ret != 0
    assert downloaded == []
    err = capsys.readouterr().err
    assert "no candidate for 'openpyx'" in err
    assert "Python library" not in err


def test_download_of_a_column_is_unchanged(tmp_path):
    ret, downloaded = _download(tmp_path, _python_catalog(tmp_path), "openpyxl-cp312")
    assert ret == 0
    assert downloaded == ["et-xmlfile-cp312", "openpyxl-cp312", "python312"]
