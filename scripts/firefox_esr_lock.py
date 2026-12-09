#!/usr/bin/env python3
"""Regenerate recipes/firefox-esr/release.lock for a Firefox ESR release.

Mozilla publishes every Firefox release under
https://archive.mozilla.org/pub/firefox/releases/<version>/ with a SHA256SUMS
file covering every archive in it, and a detached OpenPGP signature,
SHA256SUMS.asc, made with Mozilla's release signing key.  The firefox-esr
recipe's build scripts download exactly the archives listed in release.lock
and refuse any whose sha256 differs.  This script is the only thing that writes
the lock, and it writes nothing unless SHA256SUMS.asc is a good signature by
the release key below, so every sha256 in the lock traces back to Mozilla's
signature.

Bumping the recipe (see recipes/firefox-esr/recipe.yaml):

    python scripts/firefox_esr_lock.py 153.10.0esr

then set ``recipe.upstream_version`` to the release without its ``esr``
suffix (153.10.0), reset ``cvc_revision`` to 1, and put the SHA256SUMS sha256
the script prints into recipe.yaml's ``source.artifacts``.
tests/unit/test_firefox_esr_lock.py checks that the three agree.

Needs gpg on PATH.  The key file (KEY, published beside SHA256SUMS) is
imported into a throwaway keyring; the signature must come from a key whose
PRIMARY fingerprint is MOZILLA_RELEASE_KEY, whatever subkey made it (Mozilla
rotates the signing subkey every two years).

Usage:
    python scripts/firefox_esr_lock.py VERSION [--output FILE]
           [--sums FILE --asc FILE --key FILE]   # offline: use local copies
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

BASE_URL = "https://archive.mozilla.org/pub/firefox/releases"

# "Mozilla Software Releases <release@mozilla.com>", the key Mozilla signs
# Firefox releases (and geckodriver) with.  Published in each release's KEY
# file and at https://keys.openpgp.org.
MOZILLA_RELEASE_KEY = "14F26682D0916CDD81E37B6D61B7B526D98F0353"

# cvcpkg platform key -> the archive under the release directory.  Mozilla's
# macOS .dmg is universal (x86_64 + arm64), so one entry serves both.
# {v} is the full release name, e.g. 153.9.0esr.
ARCHIVES: dict[str, str] = {
    "linux-x86_64": "linux-x86_64/en-US/firefox-{v}.tar.xz",
    "linux-arm64": "linux-aarch64/en-US/firefox-{v}.tar.xz",
    "macos": "mac/en-US/Firefox {v}.dmg",
    "windows-x86_64": "win64/en-US/Firefox Setup {v}.exe",
    "windows-arm64": "win64-aarch64/en-US/Firefox Setup {v}.exe",
}

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO / "recipes" / "firefox-esr" / "release.lock"


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "cvcpkg-firefox-esr-lock"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def verify_signature(sums: Path, asc: Path, key: Path) -> str:
    """Check *asc* is a good signature of *sums* by Mozilla's release key.

    Returns the fingerprint of the subkey that signed.  Raises SystemExit on
    anything else (no gpg, bad signature, another key)."""
    gpg = shutil.which("gpg")
    if not gpg:
        sys.exit("gpg not found on PATH: it is needed to check SHA256SUMS.asc")
    # The throwaway home is passed as `--homedir .` from inside it: Git for
    # Windows' gpg is an MSYS program and takes any C:\ or C:/ home for a
    # relative path.  The files are copied in for the same reason.
    env = {k: v for k, v in os.environ.items() if k != "GNUPGHOME"}
    with tempfile.TemporaryDirectory(prefix="firefox-esr-lock-") as home:
        for src, name in ((key, "KEY"), (asc, "SHA256SUMS.asc"), (sums, "SHA256SUMS")):
            shutil.copyfile(src, Path(home) / name)
        base = [gpg, "--batch", "--homedir", "."]
        imp = subprocess.run(
            [*base, "--quiet", "--import", "KEY"],
            cwd=home,
            env=env,
            capture_output=True,
            text=True,
        )
        if imp.returncode != 0:
            sys.exit(f"gpg could not import {key}:\n{imp.stderr}")
        res = subprocess.run(
            [*base, "--status-fd", "1", "--verify", "SHA256SUMS.asc", "SHA256SUMS"],
            cwd=home,
            env=env,
            capture_output=True,
            text=True,
        )
        # gpg may leave an agent running on the home; stop it so the
        # directory can be removed (best effort).
        gpgconf = shutil.which("gpgconf")
        if gpgconf:
            subprocess.run(
                [gpgconf, "--homedir", ".", "--kill", "all"], cwd=home, env=env, capture_output=True
            )
    # [GNUPG:] VALIDSIG <signing-key-fpr> <date> <ts> <exp> <ver> <res> <pk-algo>
    #          <hash-algo> <class> <primary-key-fpr>
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 12 and parts[:2] == ["[GNUPG:]", "VALIDSIG"]:
            if parts[11].upper() != MOZILLA_RELEASE_KEY:
                sys.exit(f"SHA256SUMS is signed by {parts[11]}, not {MOZILLA_RELEASE_KEY}")
            return parts[2]
    sys.exit(f"SHA256SUMS.asc is not a valid signature of SHA256SUMS:\n{res.stderr}")


def parse_sums(text: str) -> dict[str, str]:
    """``{path: sha256}`` from a SHA256SUMS file (``<hex>  <path>`` lines)."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line.strip())
        if m:
            out[m.group(2)] = m.group(1)
    return out


def render_lock(version: str, sums_sha256: str, signer: str, sums: dict[str, str]) -> str:
    lines = [
        "# Generated by scripts/firefox_esr_lock.py -- do not edit by hand.",
        f"# Release: {BASE_URL}/{version}/",
        f"# SHA256SUMS sha256: {sums_sha256}",
        f"# SHA256SUMS.asc: good signature by subkey {signer}",
        f"#   of Mozilla's release key {MOZILLA_RELEASE_KEY}.",
        "# Columns: <cvcpkg platform> <sha256> <archive path under the release URL,",
        "#   to the end of the line (it may contain spaces)>",
        f"release {version}",
        f"sha256sums {sums_sha256}",
    ]
    for plat, pattern in ARCHIVES.items():
        path = pattern.format(v=version)
        if path not in sums:
            sys.exit(f"{path} is not in {version}'s SHA256SUMS: did Mozilla rename or drop it?")
        lines.append(f"{plat} {sums[path]} {path}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("version", help="Firefox ESR release, e.g. 153.9.0esr")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    ap.add_argument("--sums", type=Path, help="local SHA256SUMS instead of downloading")
    ap.add_argument("--asc", type=Path, help="local SHA256SUMS.asc")
    ap.add_argument("--key", type=Path, help="local KEY file")
    args = ap.parse_args(argv)

    version = args.version
    if not re.fullmatch(r"\d+\.\d+(\.\d+)?esr", version):
        ap.error(f"{version!r} is not an ESR release name such as 153.9.0esr")
    local = (args.sums, args.asc, args.key)
    if any(local) and not all(local):
        ap.error("--sums, --asc and --key go together")

    with tempfile.TemporaryDirectory(prefix="firefox-esr-lock-dl-") as tmp:
        if all(local):
            sums_p, asc_p, key_p = args.sums, args.asc, args.key
        else:
            sums_p, asc_p, key_p = (Path(tmp) / n for n in ("SHA256SUMS", "SHA256SUMS.asc", "KEY"))
            for p in (sums_p, asc_p, key_p):
                p.write_bytes(_fetch(f"{BASE_URL}/{version}/{p.name}"))
        signer = verify_signature(sums_p, asc_p, key_p)
        data = sums_p.read_bytes()

    sums_sha256 = hashlib.sha256(data).hexdigest()
    lock = render_lock(version, sums_sha256, signer, parse_sums(data.decode("utf-8")))
    args.output.write_text(lock, encoding="utf-8", newline="\n")
    print(f"wrote {args.output}")
    print(
        f"recipe.yaml: upstream_version {version.removesuffix('esr')!r}, "
        f"source.artifacts sha256 {sums_sha256}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
