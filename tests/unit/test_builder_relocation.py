"""Builder paths out of executables, and the pack-time gate that refuses them.

cmake's bin/{cmake,ctest,cpack} shipped RUNPATH
/tmp/cvcpkg-builder/cvcpkg-job-cmake-.../lib on linux for +cvc.1..+cvc.6 —
static and shared — because the relocation pass only looked at lib/*.so*, and
nothing checked the packed result.  _scrub_elf_rpaths covers the rest of the
tree; check_relocatable (run by stage_bundle) fails the pack on what is left."""

import os
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

import pytest
import yaml

from cvcpkg import builder
from cvcpkg.builder import (
    PackError,
    _complete_elf_rpaths,
    _runtime_dep_libraries,
    _scrub_elf_rpaths,
    check_relocatable,
    stage_bundle,
)
from cvcpkg.linkage import library_index, read_linkage
from tests.unit._binfixtures import elf, macho

# Loader paths are POSIX strings on every host.
JOB = "/tmp/cvcpkg-builder/cvcpkg-job-cmake-p1zl8xjl"
DEPS = f"{JOB}/cvcpkg-prefix-cmake-i60b7plm"


def _scrub(root, platform="linux", temp_prefixes=(DEPS,), skip=lambda _p: False):
    """Run the scrub with a mocked patchelf; return the patchelf calls made."""
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with mock.patch("cvcpkg.builder.subprocess.run", side_effect=fake_run):
        _scrub_elf_rpaths(root, temp_prefixes, "/x/patchelf", platform=platform, skip=skip)
    return calls


def _rpaths(path):
    return read_linkage(path).rpaths


def test_deps_prefix_runpath_becomes_origin_relative(tmp_path):
    inst = tmp_path / "install"
    for exe in ("cmake", "ctest", "cpack"):
        elf(inst / "bin" / exe, needed=["libcurl.so.4.8.0"], runpath=f"{DEPS}/lib")
    elf(inst / "libexec" / "cmake" / "helper", runpath=f"{DEPS}/lib")
    # Rewritten in place: no patchelf needed (or called).
    assert _scrub(inst) == []
    for exe in ("cmake", "ctest", "cpack"):
        link = read_linkage(inst / "bin" / exe)
        assert link.rpaths == ("$ORIGIN/../lib",)
        assert link.needed == ("libcurl.so.4.8.0",)
    assert _rpaths(inst / "libexec" / "cmake" / "helper") == ("$ORIGIN/../../lib",)


@pytest.mark.skipif(not shutil.which("readelf"), reason="readelf cross-check")
def test_in_place_rewrite_is_valid_elf(tmp_path):
    exe = elf(tmp_path / "install" / "bin" / "cmake", needed=["libc.so.6"], runpath=f"{DEPS}/lib")
    _scrub(tmp_path / "install")
    out = subprocess.run(["readelf", "-d", str(exe)], capture_output=True, text=True).stdout
    assert "Library runpath: [$ORIGIN/../lib]" in out
    assert "Shared library: [libc.so.6]" in out


def test_foreign_builder_dirs_dropped_system_dirs_kept(tmp_path):
    inst = tmp_path / "install"
    other = "/tmp/cvcpkg-builder/cvcpkg-job-curl-1j775f9y/cvcpkg-curl-llhwr8nk/install/lib"
    elf(inst / "bin" / "curl", runpath=other)
    elf(inst / "bin" / "tool", runpath=f"{other}:/usr/local/lib:$ORIGIN/../lib")
    fine = elf(inst / "bin" / "fine", runpath="$ORIGIN/../lib:/usr/pkg/lib")
    before = fine.read_bytes()
    _scrub(inst)
    assert _rpaths(inst / "bin" / "curl") == ()  # emptied search path
    assert _rpaths(inst / "bin" / "tool") == ("/usr/local/lib", "$ORIGIN/../lib")
    assert fine.read_bytes() == before  # nothing to change: not touched at all


def test_dt_rpath_stays_dt_rpath(tmp_path):
    inst = tmp_path / "install"
    elf(inst / "bin" / "old", rpath=f"{DEPS}/lib")
    _scrub(inst)
    link = read_linkage(inst / "bin" / "old")
    assert link.rpaths == ("$ORIGIN/../lib",) and link.dt_rpath


def test_growth_falls_back_to_patchelf_except_on_netbsd(tmp_path):
    # Growing .dynstr adds a PT_LOAD that NetBSD's ld.elf_so refuses to map.
    inst = tmp_path / "install"
    exe = elf(inst / "bin" / "x", runpath="/p/lib")
    before = exe.read_bytes()
    assert _scrub(inst, "netbsd", temp_prefixes=("/p",)) == []
    assert exe.read_bytes() == before
    (call,) = _scrub(inst, "linux", temp_prefixes=("/p",))
    assert call[:3] == ["/x/patchelf", "--set-rpath", "$ORIGIN/../lib"]


def test_openbsd_drops_instead_of_origin(tmp_path):
    # No $ORIGIN in OpenBSD's ld.so: the installer bakes an absolute RPATH.
    inst = tmp_path / "install"
    elf(inst / "bin" / "cmake", runpath=f"{DEPS}/lib")
    _scrub(inst, "openbsd")
    assert _rpaths(inst / "bin" / "cmake") == ()


def test_skip_is_honoured(tmp_path):
    inst = tmp_path / "install"
    so = elf(inst / "lib" / "libfoo.so.1", kind="dyn", runpath=f"{DEPS}/lib")
    _scrub(inst, skip=lambda p: p.name.startswith("libfoo"))
    assert _rpaths(so) == (f"{DEPS}/lib",)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_read_only_binary_is_rewritten_and_mode_restored(tmp_path):
    exe = elf(tmp_path / "install" / "bin" / "openssl", runpath=f"{DEPS}/lib")
    exe.chmod(0o555)
    _scrub(tmp_path / "install")
    assert _rpaths(exe) == ("$ORIGIN/../lib",)
    assert stat.S_IMODE(os.stat(exe).st_mode) == 0o555


def _complete(root, deps=()):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with mock.patch("cvcpkg.builder.subprocess.run", side_effect=fake_run):
        _complete_elf_rpaths(root, library_index(deps), "/x/patchelf")
    return {c[-1].replace("\\", "/").split("/install/", 1)[-1]: c[1:-1] for c in calls}


def test_complete_adds_the_entries_shipped_libraries_need(tmp_path):
    # openssl +cvc.6: bin/openssl with no RPATH loaded the host's libssl.so.3.
    inst, deps = tmp_path / "install", tmp_path / "deps"
    elf(inst / "bin" / "openssl", needed=["libssl.so.3", "libcrypto.so.3", "libc.so.6"])
    elf(inst / "lib" / "libssl.so.3", kind="dyn", needed=["libcrypto.so.3"], runpath="$ORIGIN")
    elf(inst / "lib" / "libcrypto.so.3", kind="dyn", runpath="$ORIGIN")
    elf(
        inst / "lib" / "engines-3" / "padlock.so",
        kind="dyn",
        needed=["libcrypto.so.3"],
        runpath="$ORIGIN",
    )
    elf(
        inst / "lib" / "ossl-modules" / "legacy.so",
        kind="dyn",
        needed=["libcrypto.so.3"],
        rpath="$ORIGIN",
    )
    elf(deps / "lib" / "libz.so.1", kind="dyn")
    elf(inst / "bin" / "sqlite3", needed=["libz.so.1"], runpath="/usr/local/lib")
    calls = _complete(inst, (deps,))
    assert calls == {
        "bin/openssl": ["--set-rpath", "$ORIGIN/../lib"],
        "lib/engines-3/padlock.so": ["--set-rpath", "$ORIGIN:$ORIGIN/.."],
        "lib/ossl-modules/legacy.so": ["--set-rpath", "$ORIGIN:$ORIGIN/..", "--force-rpath"],
        "bin/sqlite3": ["--set-rpath", "/usr/local/lib:$ORIGIN/../lib"],
    }  # libssl/libcrypto already reach each other; libc is the host's


def test_complete_needs_patchelf(tmp_path, capsys):
    elf(tmp_path / "install" / "bin" / "openssl", needed=["libssl.so.3"])
    elf(tmp_path / "install" / "lib" / "libssl.so.3", kind="dyn")
    with mock.patch("cvcpkg.builder.subprocess.run") as run:
        _complete_elf_rpaths(tmp_path / "install", {}, None)
    run.assert_not_called()
    assert "could not add $ORIGIN/../lib to bin/openssl" in capsys.readouterr().out


# ── which dependencies count: the runtime closure ──────────────


def _installed(prefix, name, files, required=(), provides=()):
    """Install dependency *name* into *prefix* as a builder job does: its files,
    then its manifest at share/libcvc-deps/<name>/manifest.yaml."""
    for f in files:
        elf(prefix / f, kind="dyn" if ".so" in f else "exec")
    manifest = {
        "schema_version": 3,
        "bundle": {"name": name},
        "contents": {"files": list(files)},
        "dependencies": {"required": [{"name": r, "version": "^1"} for r in required]},
    }
    if provides:
        manifest["provides"] = list(provides)
    meta = prefix / "share" / "libcvc-deps" / name
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "manifest.yaml").write_text(yaml.safe_dump(manifest))


def _job_prefix(deps):
    """A job prefix for openblas-on-linux: build deps and the runtime closure, mixed."""
    # Build-only: the gfortran toolchain keeps its own runtime in lib64/.
    _installed(deps, "gfortran", ["bin/gfortran", "lib64/libgcc_s.so.1", "lib64/libgfortran.so.5"])
    _installed(deps, "patchelf", ["bin/patchelf"])
    # Runtime: gcc-runtime, and curl -> openssl to have a transitive edge.
    _installed(deps, "gcc-runtime", ["lib/libgfortran.so.5", "lib/libquadmath.so.0"])
    _installed(deps, "curl", ["lib/libcurl.so.4"], required=["openssl"])
    _installed(deps, "openssl", ["lib/libssl.so.3", "lib/engines-3/padlock.so"])


def test_runtime_dep_libraries_walks_the_runtime_closure(tmp_path):
    deps = tmp_path / "deps"
    _job_prefix(deps)
    assert _runtime_dep_libraries((deps,), ["gcc-runtime", "curl"]) == {
        "libgfortran.so.5": {"lib"},
        "libquadmath.so.0": {"lib"},
        "libcurl.so.4": {"lib"},
        "libssl.so.3": {"lib"},  # through curl's own manifest
        "padlock.so": {"lib/engines-3"},
    }  # never gfortran's lib64/: a build dependency is not installed beside the bundle
    assert _runtime_dep_libraries((deps,), []) == {}
    assert _runtime_dep_libraries((None,), ["curl"]) == {}
    # dependencies.required entries, current and legacy ("[org/]name") shapes.
    assert builder._required_names([{"name": "zlib"}, "acme/curl", {"version": "^1"}]) == [
        "zlib",
        "curl",
    ]


def test_runtime_dep_libraries_falls_back_to_the_whole_prefix(tmp_path, capsys):
    deps = tmp_path / "deps"
    _job_prefix(deps)
    everything = library_index([deps])
    assert everything["libgcc_s.so.1"] == {"lib64"}
    # Caller does not know the closure.
    assert _runtime_dep_libraries((deps,), None) == everything
    # A dependency with no manifest here (an old flat-manifest bundle): the
    # closure cannot be told apart, so count everything, as before.
    elf(deps / "lib" / "libz.so.1", kind="dyn")
    assert _runtime_dep_libraries((deps,), ["curl", "zlib"]) == library_index([deps])
    assert "runtime dependency zlib has no installed manifest" in capsys.readouterr().out


def test_runtime_dep_libraries_resolves_a_provided_name(tmp_path):
    deps = tmp_path / "deps"
    _installed(deps, "openblas", ["lib/libopenblas.so.0"], provides=["blas"])
    assert _runtime_dep_libraries((deps,), ["blas"]) == {"libopenblas.so.0": {"lib"}}


def _synthesized(prefix, name, files):
    """Install *name* as ``cvcpkg install`` does a bundle that carried no
    manifest: its files, and a manifest it writes without contents."""
    for f in files:
        elf(prefix / f, kind="dyn")
    meta = prefix / "share" / "libcvc-deps" / name
    meta.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 3,
        "bundle": {"name": name},
        "dependencies": {"required": []},
        "meta": {"synthesized": True},
    }
    (meta / "manifest.yaml").write_text(yaml.safe_dump(manifest))


def test_runtime_dep_libraries_reports_unlisted_dependencies(tmp_path):
    deps = tmp_path / "deps"
    _installed(deps, "libwebp", ["lib/libwebp.so.7"], required=["dav1d"])
    _synthesized(deps, "dav1d", ["lib/libdav1d.so.7"])
    unlisted: list[str] = []
    assert _runtime_dep_libraries((deps,), ["libwebp"], unlisted) == {"libwebp.so.7": {"lib"}}
    assert unlisted == ["dav1d"]
    # An empty package lists its files too: none.
    _installed(deps, "meta-pkg", [])
    unlisted.clear()
    assert _runtime_dep_libraries((deps,), ["meta-pkg"], unlisted) == {}
    assert unlisted == []


def test_make_relocatable_reaches_runtime_deps_only(tmp_path):
    # gcc-runtime +cvc.1: libgfortran got $ORIGIN/../lib64 because its gfortran
    # build dependency, in the same job prefix, keeps libgcc_s.so.1 there.
    ctx = _ctx(
        tmp_path,
        "linux",
        "shared",
        {"build": ["gfortran", "patchelf"], "runtime": [{"name": "curl", "version": "^8"}]},
    )
    _job_prefix(ctx.prefix)
    lib = ctx.install_dir / "lib"
    elf(lib / "libgfortran.so.5.0.0", kind="dyn", needed=["libgcc_s.so.1"], runpath="$ORIGIN")
    elf(ctx.install_dir / "bin" / "tool", needed=["libcurl.so.4", "libgcc_s.so.1"])
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch.object(builder, "_patch_elf_rpath"),
        mock.patch.object(builder, "_scrub_elf_rpaths"),
        mock.patch("cvcpkg.builder.subprocess.run", side_effect=fake_run),
    ):
        builder._make_relocatable(ctx)
    # Only curl's libcurl needs reaching; libgcc_s.so.1 is the host's.
    assert calls == [
        ["/x/patchelf", "--set-rpath", "$ORIGIN/../lib", str(ctx.install_dir / "bin" / "tool")]
    ]


def _ctx(tmp_path, platform, link, depends=None):
    inst = tmp_path / "install"
    return SimpleNamespace(
        platform=platform,
        link=link,
        install_dir=inst,
        prefix=tmp_path / "deps",
        build_prefix=tmp_path / "build-prefix",
        host_prefix=tmp_path / "host-prefix",
        recipe=SimpleNamespace(raw={"depends": depends or {}}, keep_unmodified=[]),
    )


@pytest.mark.parametrize("link", ["shared", "static"])
def test_make_relocatable_scrubs_executables_for_every_link(tmp_path, link):
    ctx = _ctx(tmp_path, "linux", link)
    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch.object(builder, "_patch_elf_rpath") as lib_pass,
        mock.patch.object(builder, "_scrub_elf_rpaths") as scrub,
    ):
        builder._make_relocatable(ctx)
    assert scrub.call_count == 1
    args, kwargs = scrub.call_args
    assert args[0] == ctx.install_dir and ctx.prefix in args[1]
    assert lib_pass.called == (link == "shared")
    # lib/*.so* belongs to _patch_elf_rpath on shared builds, to the scrub otherwise.
    so = ctx.install_dir / "lib" / "libfoo.so.1"
    assert kwargs["skip"](so) == (link == "shared")
    assert kwargs["skip"](ctx.install_dir / "bin" / "foo") is False


@pytest.mark.parametrize(
    "platform,patchelf",
    [("linux", None), ("freebsd", None), ("netbsd", None), ("netbsd", "/x/patchelf")],
    ids=[
        "linux-no-patchelf",
        "freebsd-no-patchelf",
        "netbsd-no-patchelf",
        "netbsd-even-with-patchelf",
    ],
)
def test_lib_so_goes_to_the_in_place_scrub_when_patchelf_cannot_be_used(
    tmp_path, platform, patchelf
):
    """The $ORIGIN pass prepends $ORIGIN with patchelf, which grows .dynstr and
    adds a PT_LOAD.  With no patchelf it cannot run (a BSD builder: readline was
    packed with its scratch RPATH and failed the pack gate); on NetBSD it must
    not, because ld.elf_so refuses the result ("wrong number of segments
    (3 != 2)", python312's _ssl).  Either way lib/**/*.so* goes to the scrub,
    which rewrites in place and never grows anything."""
    ctx = _ctx(tmp_path, platform, "shared")
    with (
        mock.patch.object(builder, "_find_patchelf", return_value=patchelf),
        mock.patch.object(builder, "_patch_elf_rpath") as lib_pass,
        mock.patch.object(builder, "_scrub_elf_rpaths") as scrub,
        mock.patch.object(builder, "_complete_elf_rpaths"),
    ):
        builder._make_relocatable(ctx)
    assert not lib_pass.called
    _, kwargs = scrub.call_args
    assert kwargs["skip"](ctx.install_dir / "lib" / "libreadline.so.8.3") is False


def test_freebsd_with_patchelf_keeps_the_origin_pass(tmp_path):
    ctx = _ctx(tmp_path, "freebsd", "shared")
    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch.object(builder, "_patch_elf_rpath") as lib_pass,
        mock.patch.object(builder, "_scrub_elf_rpaths") as scrub,
        mock.patch.object(builder, "_complete_elf_rpaths"),
    ):
        builder._make_relocatable(ctx)
    assert lib_pass.called
    _, kwargs = scrub.call_args
    assert kwargs["skip"](ctx.install_dir / "lib" / "libreadline.so.8.3") is True


@pytest.mark.parametrize("platform,runs", [("linux", True), ("freebsd", False), ("netbsd", False)])
def test_make_relocatable_completes_rpaths_on_linux_only(tmp_path, platform, runs):
    ctx = _ctx(tmp_path, platform, "shared", {"build": ["cmake"], "runtime": ["zlib"]})
    dep_libs = {"libz.so.1": {"lib"}}
    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch.object(builder, "_patch_elf_rpath"),
        mock.patch.object(builder, "_scrub_elf_rpaths"),
        mock.patch.object(builder, "_runtime_dep_libraries", return_value=dep_libs) as libs,
        mock.patch.object(builder, "_complete_elf_rpaths") as complete,
    ):
        builder._make_relocatable(ctx)
    assert complete.called == runs
    if runs:
        libs.assert_called_once_with((ctx.prefix,), ["zlib"])  # runtime deps only
        complete.assert_called_once_with(ctx.install_dir, dep_libs, "/x/patchelf")


def test_make_relocatable_macos_passes_deps_prefix(tmp_path):
    ctx = _ctx(tmp_path, "macos", "static")
    with mock.patch.object(builder, "_patch_macos_install_names") as mac:
        builder._make_relocatable(ctx)
    # A cross build's host prefix is scratch too: nothing may point into it.
    mac.assert_called_once_with(
        ctx.install_dir,
        (ctx.prefix,),
        (ctx.prefix, ctx.build_prefix, ctx.host_prefix, ctx.install_dir),
    )


# ── package.keep_unmodified ─────────────────────────────────────


def test_keep_unmodified_objects_are_left_byte_for_byte(tmp_path):
    """firefox-esr: Mozilla's Linux libraries apply their own packed relocations
    from tags patchelf does not know, and Firefox exited without a word once the
    $ORIGIN pass had grown libxul.so.  Kept objects are not touched; the rest of
    the tree is relocated as before, and may still find libraries in kept dirs."""
    ctx = _ctx(tmp_path, "linux", "shared")
    ctx.recipe.keep_unmodified = ["libexec/firefox-esr/**"]
    fx = ctx.install_dir / "libexec" / "firefox-esr"
    xul = elf(fx / "libxul.so", kind="dyn", needed=["libnss3.so"], runpath=f"{DEPS}/lib")
    nss = elf(fx / "gmp" / "libnss3.so", kind="dyn")
    tool = elf(ctx.install_dir / "bin" / "tool", needed=["libnss3.so"], runpath=f"{DEPS}/lib")
    kept_before = {p: p.read_bytes() for p in (xul, nss)}
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch("cvcpkg.builder.subprocess.run", side_effect=fake_run),
    ):
        builder._make_relocatable(ctx)
    assert {p: p.read_bytes() for p in (xul, nss)} == kept_before
    assert not [c for c in calls if "firefox-esr" in c[-1].replace("\\", "/")]
    # bin/tool: its builder RUNPATH scrubbed in place, then $ORIGIN added for
    # the libnss3.so that only a kept directory ships.
    assert DEPS not in ":".join(_rpaths(tool))
    tool_calls = [c for c in calls if c[-1] == str(tool)]
    assert len(tool_calls) == 1
    assert "$ORIGIN/../libexec/firefox-esr/gmp" in tool_calls[0][2]


def test_keep_unmodified_reaches_every_pass(tmp_path):
    ctx = _ctx(tmp_path, "linux", "shared", {"runtime": []})
    ctx.recipe.keep_unmodified = ["libexec/firefox-esr"]  # a directory keeps its tree
    kept = ctx.install_dir / "libexec" / "firefox-esr" / "libxul.so"
    other = ctx.install_dir / "lib" / "libfoo.so.1"
    elf(kept, kind="dyn")
    elf(other, kind="dyn")
    with (
        mock.patch.object(builder, "_find_patchelf", return_value="/x/patchelf"),
        mock.patch.object(builder, "_patch_elf_rpath") as lib_pass,
        mock.patch.object(builder, "_relativize_elf_needed") as needed,
        mock.patch.object(builder, "_scrub_elf_rpaths") as scrub,
        mock.patch.object(builder, "_complete_elf_rpaths") as complete,
    ):
        builder._make_relocatable(ctx)
    for pass_ in (lib_pass, needed, complete):
        keep = pass_.call_args.kwargs["keep"]
        assert keep(kept) is True and keep(other) is False
    skip = scrub.call_args.kwargs["skip"]
    assert skip(kept) is True
    assert skip(ctx.install_dir / "bin" / "foo") is False


def test_keep_unmodified_reaches_the_macos_pass(tmp_path):
    ctx = _ctx(tmp_path, "macos", "shared")
    ctx.recipe.keep_unmodified = ["libexec/firefox-esr/**"]
    app = ctx.install_dir / "libexec" / "firefox-esr" / "Firefox.app" / "Contents" / "MacOS"
    macho(app / "XUL", filetype="dylib")
    with mock.patch.object(builder, "_patch_macos_install_names") as mac:
        builder._make_relocatable(ctx)
    keep = mac.call_args.kwargs["keep"]
    assert keep(app / "XUL") is True
    assert keep(ctx.install_dir / "lib" / "libz.1.dylib") is False


def test_keep_unmodified_glob_that_matches_nothing_fails_the_build(tmp_path):
    (tmp_path / "libexec" / "firefox-esr").mkdir(parents=True)
    with pytest.raises(builder.BuildError, match="libexec/firefox/\\*\\*' matches nothing"):
        builder._kept_unmodified(tmp_path, ["libexec/firefox/**"])
    assert builder._kept_unmodified(tmp_path, []) is None


# ── the gate ────────────────────────────────────────────────────


def _bundle(platform):
    return {"name": "cmake", "version": "3.31.7+cvc.8", "platform": platform, "arch": "x86_64"}


def test_stage_bundle_refuses_builder_runpath(tmp_path):
    inst = tmp_path / "install"
    elf(inst / "bin" / "cmake", needed=["libcurl.so.4.8.0"], runpath=f"{DEPS}/lib")
    with pytest.raises(PackError) as exc:
        stage_bundle(inst, {"bundle": _bundle("linux")}, tmp_path / "staging")
    msg = str(exc.value)
    assert "bin/cmake: RUNPATH" in msg and f"{DEPS}/lib" in msg
    assert "cmake (linux/x86_64)" in msg


def test_stage_bundle_refuses_make_mangled_origin(tmp_path):
    # An autotools recipe's `-Wl,-rpath,$ORIGIN` in LDFLAGS: make read `$O`.
    inst = tmp_path / "install"
    elf(inst / "lib" / "libxshmfence.so.1", kind="dyn", runpath="RIGIN:/usr/pkg/lib")
    with pytest.raises(PackError) as exc:
        stage_bundle(inst, {"bundle": _bundle("netbsd")}, tmp_path / "staging")
    msg = str(exc.value)
    assert "lib/libxshmfence.so.1: RUNPATH RIGIN" in msg
    assert "mangled $ORIGIN" in msg
    assert "cvc_make_origin_rpath" in msg  # tells the recipe author what to write


def test_stage_bundle_refuses_mangled_executable_rpath(tmp_path):
    # The pack-time $ORIGIN pass only rewrites lib/**/*.so: openssh's and
    # alsa-lib's executables kept RIGIN on Linux.
    inst = tmp_path / "install"
    elf(inst / "lib" / "libasound.so.2", kind="dyn", runpath="$ORIGIN", soname="libasound.so.2")
    elf(inst / "bin" / "aserver", runpath="RIGIN:$ORIGIN/../lib")
    with pytest.raises(PackError, match="bin/aserver: RUNPATH RIGIN"):
        stage_bundle(inst, {"bundle": _bundle("linux")}, tmp_path / "staging")


def test_stage_bundle_accepts_relocatable_tree(tmp_path, capsys):
    inst = tmp_path / "install"
    elf(inst / "bin" / "cmake", needed=["libcurl.so.4.8.0"], runpath="$ORIGIN/../lib")
    staging = tmp_path / "staging"
    stage_bundle(inst, {"bundle": _bundle("linux")}, staging)
    assert (staging / "share" / "libcvc-deps" / "cmake" / "manifest.yaml").is_file()
    assert "relocatable OK — 1 binary object(s) checked" in capsys.readouterr().out


def test_stage_bundle_treats_install_dir_as_a_build_path(tmp_path):
    # pack --from-prefix hands its own stage dir over as install_dir.
    inst = "/srv/ci/libcvc/stage"
    root = tmp_path / "stage"
    elf(root / "bin" / "app", runpath=f"{inst}/lib")
    check_relocatable(root, _bundle("linux"))  # unknown dir: not flagged
    with pytest.raises(PackError):
        check_relocatable(root, _bundle("linux"), temp_prefixes=[inst])


def test_stage_bundle_refuses_unreachable_shipped_library(tmp_path):
    inst, deps = tmp_path / "install", tmp_path / "deps"
    elf(inst / "bin" / "cmake", needed=["libcurl.so.4.8.0"])  # no RUNPATH
    elf(deps / "lib" / "libcurl.so.4.8.0", kind="dyn")
    with pytest.raises(PackError, match="bin/cmake: NEEDED libcurl.so.4.8.0"):
        stage_bundle(inst, {"bundle": _bundle("linux")}, tmp_path / "s1", dep_prefixes=(deps,))
    stage_bundle(inst, {"bundle": _bundle("linux")}, tmp_path / "s2")  # deps unknown: host's


def test_stage_bundle_demands_only_runtime_closure_libraries(tmp_path):
    inst, deps = tmp_path / "install", tmp_path / "deps"
    _job_prefix(deps)
    elf(inst / "bin" / "tool", needed=["libgcc_s.so.1"])  # no RUNPATH
    bundle = _bundle("linux")
    # gfortran is only a build dependency: its libgcc_s.so.1 is not installed
    # beside the bundle, so the host's copy is the right one.
    manifest = {"bundle": bundle, "dependencies": {"required": [{"name": "gcc-runtime"}]}}
    stage_bundle(inst, manifest, tmp_path / "s1", dep_prefixes=(deps,))
    # Without the manifest's dependency list every library in the prefix counts.
    with pytest.raises(PackError, match="NEEDED libgcc_s.so.1 .shipped in lib64/"):
        stage_bundle(inst, {"bundle": bundle}, tmp_path / "s2", dep_prefixes=(deps,))
    # A runtime dependency's library must be reachable.
    elf(inst / "bin" / "tool", needed=["libquadmath.so.0"])
    with pytest.raises(PackError, match="bin/tool: NEEDED libquadmath.so.0"):
        stage_bundle(inst, manifest, tmp_path / "s3", dep_prefixes=(deps,))


def test_stage_bundle_linkage_allow(tmp_path):
    inst = tmp_path / "install"
    macho(inst / "bin" / "v", loads=["/Library/Frameworks/Vendor.framework/Vendor"])
    with pytest.raises(PackError, match="outside the OS"):
        stage_bundle(inst, {"bundle": _bundle("macos")}, tmp_path / "s1")
    stage_bundle(
        inst,
        {"bundle": _bundle("macos")},
        tmp_path / "s2",
        linkage_allow=["/Library/Frameworks/Vendor.framework/"],
    )


# ── libraries nothing declares ──────────────────────────────────


def test_stage_bundle_refuses_undeclared_prefix_library_macos(tmp_path):
    # ffmpeg-lgpl 7.1.2+cvc.1: pack-all's shared prefix held iconv, never declared.
    inst, deps = tmp_path / "install", tmp_path / "deps"
    macho(
        inst / "lib" / "libavcodec.61.dylib",
        filetype="dylib",
        loads=["@rpath/libiconv.2.dylib", "@rpath/libz.1.dylib", "/usr/lib/libSystem.B.dylib"],
        rpaths=["@loader_path"],
    )
    _installed(deps, "iconv", ["lib/libiconv.2.dylib"])
    _installed(deps, "zlib", ["lib/libz.1.dylib"])
    bundle = {**_bundle("macos"), "name": "ffmpeg-lgpl"}
    manifest = {"bundle": bundle, "dependencies": {"required": [{"name": "zlib"}]}}
    with pytest.raises(PackError) as exc:
        stage_bundle(inst, manifest, tmp_path / "s1", dep_prefixes=(deps,))
    msg = str(exc.value)
    assert "lib/libavcodec.61.dylib: LC_LOAD_DYLIB @rpath/libiconv.2.dylib" in msg
    assert "@rpath/libz.1.dylib" not in msg
    assert "In the build prefix, libiconv.2.dylib is iconv's." in msg
    # cvc.2 declares iconv.
    cvc2 = {**manifest, "dependencies": {"required": [{"name": "zlib"}, {"name": "iconv"}]}}
    stage_bundle(inst, cvc2, tmp_path / "s2", dep_prefixes=(deps,))
    # Without a deps prefix the runtime closure is unknown, so this is not checked.
    stage_bundle(inst, manifest, tmp_path / "s3")
    stage_bundle(
        inst,
        manifest,
        tmp_path / "s4",
        dep_prefixes=(deps,),
        linkage_allow=["@rpath/libiconv.2.dylib"],
    )


def test_stage_bundle_counts_unlisted_libraries_for_a_synthesized_manifest(tmp_path, capsys):
    # dav1d 1.4.3+cvc.1 carried no manifest, so the one cvcpkg install wrote
    # lists no files: its dylib must not read as undeclared, iconv's still does.
    inst, deps = tmp_path / "install", tmp_path / "deps"
    macho(
        inst / "lib" / "libavcodec.61.dylib",
        filetype="dylib",
        loads=["@rpath/libdav1d.7.dylib", "@rpath/libiconv.2.dylib"],
        rpaths=["@loader_path"],
    )
    _synthesized(deps, "dav1d", ["lib/libdav1d.7.dylib"])
    _installed(deps, "iconv", ["lib/libiconv.2.dylib"])
    bundle = {**_bundle("macos"), "name": "ffmpeg-lgpl"}
    manifest = {"bundle": bundle, "dependencies": {"required": [{"name": "dav1d"}]}}
    with pytest.raises(PackError) as exc:
        stage_bundle(inst, manifest, tmp_path / "s1", dep_prefixes=(deps,))
    msg = str(exc.value)
    assert "@rpath/libiconv.2.dylib" in msg and "@rpath/libdav1d.7.dylib" not in msg
    assert "runtime dependencies dav1d list no installed files" in capsys.readouterr().out
    # Without the unlisted dependency, nothing vouches for dav1d's dylib.
    bare = {**manifest, "dependencies": {"required": []}}
    with pytest.raises(PackError, match="@rpath/libdav1d.7.dylib"):
        stage_bundle(inst, bare, tmp_path / "s2", dep_prefixes=(deps,))


def test_stage_bundle_refuses_undeclared_prefix_library_elf(tmp_path):
    # gettext on linux/arm64 NEEDED the shared prefix's libiconv.so.2.
    inst, deps = tmp_path / "install", tmp_path / "deps"
    _job_prefix(deps)  # gfortran's lib64/libgcc_s.so.1 is the OS's, not a leak
    _installed(deps, "iconv", ["lib/libiconv.so.2"])
    elf(
        inst / "lib" / "libintl.so.8",
        kind="dyn",
        needed=["libiconv.so.2", "libgcc_s.so.1", "libc.so.6"],
        runpath="$ORIGIN",
    )
    bundle = {**_bundle("linux"), "name": "gettext", "arch": "arm64"}
    manifest = {"bundle": bundle, "dependencies": {"required": []}}
    with (
        mock.patch.object(builder, "detect_platform", return_value="linux"),
        mock.patch.object(builder._linkage, "system_libraries", return_value=frozenset()) as probe,
    ):
        with pytest.raises(PackError) as exc:
            stage_bundle(inst, manifest, tmp_path / "s1", dep_prefixes=(deps,))
        probe.assert_called_with("linux")
        # Packing natively, a library in the OS's own directories is the OS's.
        probe.return_value = frozenset({"libiconv.so.2"})
        stage_bundle(inst, manifest, tmp_path / "s2", dep_prefixes=(deps,))
    msg = str(exc.value)
    assert "lib/libintl.so.8: NEEDED libiconv.so.2 (only the build prefix has it, in lib/" in msg
    assert "libgcc_s" not in msg
    assert "In the build prefix, libiconv.so.2 is iconv's." in msg
    # Packed for another OS than the host's, whose directories say nothing.
    with (
        mock.patch.object(builder, "detect_platform", return_value="windows"),
        mock.patch.object(builder._linkage, "system_libraries") as probe,
    ):
        with pytest.raises(PackError):
            stage_bundle(inst, manifest, tmp_path / "s3", dep_prefixes=(deps,))
        probe.assert_not_called()


def test_stage_bundle_refuses_a_bsd_host_package_library(tmp_path):
    # OpenBSD's ffmpeg-lgpl 7.1.2+cvc.1 linked the ports libiconv.so.7.1 (env-openbsd.sh
    # puts /usr/local on -L), and postgresql's libpq the ports perl's libperl.
    inst, deps = tmp_path / "install", tmp_path / "deps"
    _installed(deps, "zlib", ["lib/libz.so.6.0"])
    core = "/usr/local/lib/perl5/5.36/mach/CORE"
    elf(
        inst / "lib" / "libavcodec.so.61.19",
        kind="dyn",
        needed=["libiconv.so.7.1", "libperl.so.25.0", "libc.so.100.3"],
        runpath=f"$ORIGIN:{core}",
    )
    bundle = {**_bundle("openbsd"), "name": "ffmpeg-lgpl"}
    manifest = {"bundle": bundle, "dependencies": {"required": []}}
    host = {"libiconv.so.7.1": {"/usr/local/lib"}, "libperl.so.25.0": {core}}
    with (
        mock.patch.object(builder, "detect_platform", return_value="openbsd"),
        mock.patch.object(builder._linkage, "system_libraries", return_value=frozenset()),
        mock.patch.object(builder._linkage, "host_package_libraries", return_value=host) as probe,
    ):
        with pytest.raises(PackError) as exc:
            stage_bundle(inst, manifest, tmp_path / "s1", dep_prefixes=(deps,))
    platform, kwargs = probe.call_args.args[0], probe.call_args.kwargs
    assert platform == "openbsd" and core in kwargs["extra_dirs"]
    msg = str(exc.value)
    assert (
        "lib/libavcodec.so.61.19: NEEDED libiconv.so.7.1 "
        "(only the build host's packages have it, in /usr/local/lib/;" in msg
    )
    assert f"NEEDED libperl.so.25.0 (only the build host's packages have it, in {core}/;" in msg
    assert "only the build host's packages have (libiconv.so.7.1, libperl.so.25.0)" in msg
    # Packing for OpenBSD anywhere else, the host's packages are not OpenBSD's.
    with (
        mock.patch.object(builder, "detect_platform", return_value="linux"),
        mock.patch.object(builder._linkage, "host_package_libraries") as probe,
    ):
        stage_bundle(inst, manifest, tmp_path / "s2", dep_prefixes=(deps,))
        probe.assert_not_called()
