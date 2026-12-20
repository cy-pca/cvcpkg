# Firefox and geckodriver for browser tests

Two recipes give tests a real Firefox from cvcpkg, the same way they get
everything else:

- **`firefox-esr`**: Mozilla's Firefox ESR release build, laid out under
  `libexec/firefox-esr`. It is `redistributable: false`: it is never
  published, and `cvcpkg install firefox-esr` builds it on the installing
  machine, which downloads it from archive.mozilla.org.
- **`geckodriver`**: Mozilla's WebDriver server for Firefox, `bin/geckodriver`.
  An ordinary MPL-2.0 package that can be published.

The first consumer is libcvc's web tests: the arigl-web smoke tests, the tests
driven by `src/ari/tests/fake_browser.py`, and checks of Firefox-specific
behaviour such as its clipboard paste pop-up.

## Platforms

Mozilla publishes Firefox release builds for these platforms, and the recipes
cover all of them:

| cvcpkg platform | Mozilla archive | Recipe status |
|---|---|---|
| windows-x86_64 | `win64/en-US/Firefox Setup <v>.exe` | built and tested: Windows 11, and GitHub's windows-latest (pwsh 7) |
| windows-arm64 | `win64-aarch64/en-US/Firefox Setup <v>.exe` | written, not built: no cvcpkg workflow has a Windows arm64 runner |
| macos-arm64, macos-x86_64 | `mac/en-US/Firefox <v>.dmg` (universal) | built and tested: GitHub's macos-latest (arm64) and macos-15-intel |
| linux-x86_64 | `linux-x86_64/en-US/firefox-<v>.tar.xz` | built and tested: GitHub's ubuntu-22.04 |
| linux-arm64 | `linux-aarch64/en-US/firefox-<v>.tar.xz` | built and tested: GitHub's ubuntu-22.04-arm |

"Built and tested" means a `cvcpkg build firefox-esr --with-deps` that ran the
whole test: `--headless --version` from libexec and from `bin/`, a headless
WebDriver session through geckodriver, and a relocated copy. The GitHub runs
are the check-only `macos-recipe-check`, `linux-arm-recipe-check` and
`windows-recipe-check` workflows (deps built from source, nothing published).

geckodriver's releases cover the same platforms (macOS as one universal
binary). It is built and tested on the same platforms as Firefox, and on the
dev cluster's Linux and Windows builders.

Not covered:

- **FreeBSD, OpenBSD, NetBSD, Haiku.** Mozilla ships no binaries for them.
  FreeBSD (`www/firefox-esr`, `www/geckodriver`) and OpenBSD (`firefox-esr`,
  `geckodriver`) package both, and NetBSD has Firefox in pkgsrc. Those
  packages are built against the OS's own libraries under `/usr/local` or
  `/usr/pkg` and cannot be relocated into a cvcpkg prefix, so on a BSD a
  test should use the system's Firefox (see [Locating the browser](#locating-the-browser)).
  A cvcpkg geckodriver for the BSDs is feasible later: it is plain Rust,
  and cvcpkg has a `rust` recipe and BSD builders.
- **32-bit Linux and 32-bit Windows.** cvcpkg does not target them. Mozilla's
  last 32-bit Linux build is ESR 140.
- **wasm, wasi, cosmo.** No browser there.

## Repackage the release, or build from source

The recipes repackage Mozilla's own release builds; nothing is compiled.

- Mozilla's builds are the ones users run, are signed, and are what a test
  against "Firefox" should mean.
- A Firefox source build is heavy: rust, clang, nodejs, cbindgen, nasm and the
  GTK 3 development stack, and an hour or more per platform on a large
  machine. It would also have to be unbranded, because a build that is not
  Mozilla's may not use the Firefox name without Mozilla's permission.
  An unbranded build is still worth doing later for one reason: unlike these
  recipes, it could be published (see "Licensing and redistribution"). For
  a platform Mozilla does not build for (the BSDs), the OS's own packages
  remain the better answer.

Every download is checked before use:

- **Firefox.** `scripts/firefox_esr_lock.py <version>` downloads the
  release's `SHA256SUMS`, `SHA256SUMS.asc` and `KEY`, and writes
  `recipes/firefox-esr/release.lock` only if the signature is good and comes
  from Mozilla's release key (primary fingerprint
  `14F2 6682 D091 6CDD 81E3 7B6D 61B7 B526 D98F 0353`). The build scripts
  check each archive against the lock's sha256. On top of that, build.ps1
  refuses an installer whose Authenticode signature is not Mozilla
  Corporation's, and build.sh refuses a macOS app unless
  `codesign --verify --deep --strict` passes and the team ID is Mozilla's
  (`43AQ936H96`).
- **geckodriver.** The sha256 of each release asset is pinned in the scripts.
  geckodriver's only binary distribution is the release page of
  `github.com/mozilla/geckodriver`; it is not on archive.mozilla.org. When
  pinning, the Linux tarballs' `.asc` signatures were checked against the same
  Mozilla release key, and build.ps1 checks geckodriver.exe's Authenticode
  signature on every build.

How each platform is unpacked, without running an installer:

- **Linux.** The tarball's `firefox/` directory becomes `libexec/firefox-esr`.
  `bin/firefox` is a relative symlink to it, as in Mozilla's own install
  instructions.
- **macOS.** The `.dmg` is attached read-only, and `Firefox.app` is copied with
  `ditto` to `libexec/firefox-esr/Firefox.app`. `bin/firefox` is a launcher
  script that resolves the prefix first. Started through a path with `..` in
  it, Firefox cannot find its bundle and stops with "Couldn't load XPCOM".
- **Every platform.** The recipe lists `libexec/firefox-esr/**` under
  `package.keep_unmodified`, so cvcpkg's post-build relocation passes leave
  Mozilla's tree byte for byte as shipped. On Linux this matters: Mozilla's
  libraries apply their own packed relocations from dynamic tags that patchelf
  does not know (`DT_RELR` and its size and entry-size tags, moved to
  0x8000023-0x8000025). When the `$ORIGIN` pass grew libxul.so, Firefox exited
  at once with no message. The libraries need no RUNPATH, because `firefox`
  loads them by absolute path before libxul. On macOS, the option keeps the
  install-name pass from rewriting and ad hoc re-signing Mozilla's signed app.
- **Windows.** Mozilla ships Windows Firefox only as an installer. The full
  installer is a 7-Zip self-extracting archive, and Windows' own `tar.exe`
  (bsdtar, in `System32` since Windows 10 1803) reads its 7z payload
  directly. The build unpacks the payload's `core\` folder in its build
  directory, moves it to `libexec\firefox-esr`, and cvcpkg installs it under
  the prefix like any other package. The installer never runs: no window
  opens, nothing goes to `Program Files`, and nothing is registered (no
  registry entries, shortcuts, maintenance service or scheduled task). The installer's own `/ExtractDir=` option gives the same
  72 files, byte for byte, but it shows an extraction window, so the build
  does not use it. `bin\firefox.cmd` is a shim for people.

## ESR, pinning and updates

The recipe tracks **ESR** (Extended Support Release), not rapid release:

- One ESR major a year (140 in 2025, 153 in 2026), with web-platform features
  frozen and security fixes in dot releases every four weeks. Tests see the
  same engine behaviour for a year, and a version bump is a security update,
  not a new feature set.
- Rapid release changes behaviour every four weeks. If a test needs it, a
  `firefox` recipe can reuse the same scripts with a release lock that points
  at `releases/<n>.0/`. The `provides: [firefox-browser]` slot keeps the two
  from sharing a prefix.

Pinning and bumping:

- The release is pinned in `recipes/firefox-esr/release.lock`. The archive
  paths and sha256 values in it come only from Mozilla's signed `SHA256SUMS`.
- `recipe.yaml` documents the release (`upstream_version` 153.9.0, the `esr`
  suffix dropped because cvcpkg versions are SemVer) and the sha256 of that
  `SHA256SUMS`. `tests/unit/test_firefox_esr_lock.py` fails if the recipe and
  the lock disagree.
- A bump is `python scripts/firefox_esr_lock.py <version>esr`, then the two
  recipe.yaml edits the script prints and `cvc_revision: 1`. Nothing watches
  for new releases yet. Mozilla lists them at
  `https://archive.mozilla.org/pub/firefox/releases/` and in
  `https://product-details.mozilla.org/1.0/firefox_versions.json`
  (`FIREFOX_ESR`).
- On Linux and Windows the build adds `distribution/policies.json` with the
  `DisableAppUpdate` enterprise policy. Without it, a Firefox in a writable
  prefix updates itself and the prefix silently stops being the pinned
  release. On macOS that file would have to go inside the sealed app, so the
  app is left as Mozilla signed it. WebDriver sessions do not update anyway:
  the automation preferences geckodriver and Firefox's remote agent apply
  turn the updater off.

## Headless use and WebDriver

- `firefox --headless` needs no display on any platform. The Linux build
  still loads the host's GTK 3, ALSA, X11 client and D-Bus libraries
  (Debian/Ubuntu: `libgtk-3-0 libasound2 libx11-xcb1 libdbus-1-3`, with a
  `t64` suffix on Ubuntu 24.04), which cvcpkg does not package. The recipe's
  test lists the ones that are missing and skips the launch, unless
  `CVC_FIREFOX_REQUIRE_LAUNCH=1` makes that a failure.
- geckodriver is a separate package because it is released on its own
  schedule and works with any Firefox, including a BSD's system Firefox.
  `firefox-esr` build-depends on it, for its test only.
- The firefox-esr test runs `firefox --headless --version` from the prefix,
  then a whole headless WebDriver session through geckodriver: load a `data:`
  URL, read the title back, run a script, check `browserVersion` and the user
  agent. Last, it starts a copy of the tree from another directory.

### Locating the browser

A test should take the browser from the cvcpkg prefix it already uses for
its other dependencies, and fall back to the system:

| | Firefox executable (`--binary`) | geckodriver |
|---|---|---|
| Linux | `<prefix>/libexec/firefox-esr/firefox` (or `<prefix>/bin/firefox`) | `<prefix>/bin/geckodriver` |
| macOS | `<prefix>/libexec/firefox-esr/Firefox.app/Contents/MacOS/firefox` (or `<prefix>/bin/firefox`) | `<prefix>/bin/geckodriver` |
| Windows | `<prefix>\libexec\firefox-esr\firefox.exe` | `<prefix>\bin\geckodriver.exe` |
| BSDs | `firefox-esr` or `firefox` on `PATH` | `geckodriver` on `PATH` |

Windows' `bin\firefox.cmd` cannot be a WebDriver binary: geckodriver has to
start and stop the browser process itself, not a `cmd.exe` wrapper around it.
An override variable such as `FIREFOX_BIN` / `GECKODRIVER_BIN` is for the
consuming test harness to define.

## Licensing and redistribution

- **Licences.** Firefox and geckodriver are MPL-2.0. Firefox includes
  third-party components under other licences, all listed in `about:license`
  of the installed browser.
- **Mozilla's trademark and distribution policies.** Mozilla's
  [Distribution Policy](https://www.mozilla.org/en-US/foundation/trademarks/distribution-policy/)
  lets anyone hand out unaltered copies of current Firefox releases without
  asking, for free and without collecting personal data. It does not cover
  moving files, changing the installation process, or anything but the most
  recent release: those make a modified version, which needs Mozilla's prior
  written consent to carry the Firefox name. A cvcpkg bundle is a relocated
  tree taken out of Mozilla's installer or disk image and pinned to one ESR
  release. The policy does not name package-manager repositories.
- **So `firefox-esr` is `redistributable: false`**, the model cuda-toolkit
  and msvc already use. cvcpkg never packs, fleet-builds or publishes it, and
  the server refuses it. The recipe itself (URLs and checksums, no Mozilla
  files) can still be pushed and shown on the package page. `cvcpkg install
  firefox-esr` downloads Firefox from Mozilla on the user's machine, the way
  a user downloads it from mozilla.org. The one change made to it, the update
  policy file on Linux and Windows, stays on that machine; every file Mozilla
  shipped is left as it was (`package.keep_unmodified`).
- **Publishing a Firefox bundle would need one of two things**: written
  permission from Mozilla (trademark-permissions@mozilla.com) for this
  repackaging, or an unbranded source build. The unbranded build is the
  planned route, as a later, separate recipe: Firefox's own source, built
  with `--disable-official-branding` and shipped under another name, so it
  can be published. It has not been started. Until it exists, `firefox-esr`
  stays install-only.
- **geckodriver can be published.** The binaries are unchanged, its name is
  not the Firefox mark, and MPL-2.0 allows redistribution as long as
  recipients are told where the source is. The package ships
  `share/doc/geckodriver/SOURCE`, pointing at the mozilla-central changeset
  the release notes name, and the MPL text in
  `share/licenses/geckodriver/LICENSE`. geckodriver 0.37.1 is published for
  Linux x86_64 and arm64, macOS arm64 and x86_64, and Windows x86_64 (not
  Windows arm64: no build runner).
- **`cvcpkg install firefox-esr` installs geckodriver first.** A recipe that
  is never published is built on the installing machine, and cvcpkg puts its
  build and runtime dependencies in the prefix before that build. geckodriver
  is a build dependency (the test drives Firefox through it), so it comes
  from the catalog without `--fallback-to-source`. cvcpkg 2.5.15 and older
  added only runtime dependencies, so `cvcpkg install firefox-esr` alone
  failed its test with "geckodriver (a build dependency) not found". With
  those clients, install both: `cvcpkg install geckodriver firefox-esr`.
