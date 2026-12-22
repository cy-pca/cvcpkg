# Lifecycle hooks: packages with effects outside the prefix

> **Status: prototype** (branch `feat/lifecycle-hooks`). It is the imperative
> `script:` / `teardown:` slot of [roadmap/config-management.md](roadmap/config-management.md),
> without the typed `state:` resources, generations or `prefix.db` that roadmap
> designs. Nothing here is released.

Most packages only put files in a prefix, and `cvcpkg uninstall` takes them
out again. A package can also stand for something outside the prefix: a VM, a
network, a service. Its recipe declares a `lifecycle:` block, and then:

- `cvcpkg install` takes `--param` values for it, records them in the prefix,
  and runs its **install** hook after its files are in place;
- `cvcpkg uninstall` runs its **plan** hook and shows what it reports (the
  damage), asks before going on, runs its **uninstall** hook with the recorded
  values, and only then removes the files.

## The recipe block

```yaml
lifecycle:
  params:
    - name: vm                       # [a-z][a-z0-9_]*
      default: nbx-test              # absent = required
      pattern: "^[a-z][a-z0-9-]{0,62}$"   # re.fullmatch against the value
      description: the VM's Incus instance name
  install: libexec/netbox-vm/install.sh      # paths relative to the prefix
  plan: libexec/netbox-vm/plan.sh
  uninstall: libexec/netbox-vm/uninstall.sh
```

The scripts are package files, so they ship in the bundle and its sha256 (and
signature) cover them; `install` reads the block from the recipe copy every
bundle carries (`share/libcvc-deps/<name>/recipe/recipe.yaml`). Each runs under
bash, in the prefix, with stdin closed and cvcpkg's tokens scrubbed from the
environment, and gets:

| Variable | Value |
|----------|-------|
| `CVC_PREFIX` | the install prefix |
| `CVC_PACKAGE` | the package name |
| `CVC_LIFECYCLE_PHASE` | `install`, `plan` or `uninstall` |
| `CVC_PARAM_<NAME>` | each parameter, name upper-cased |

`plan` must be read-only: its standard output is the damage report.

## Install

```bash
cvcpkg install netbox-vm --prefix ./ops \
    --param vm=nbx-test --param netbox-vm:project=lab-test
```

- `--param KEY=VALUE` goes to every named package that declares `KEY`;
  `PKG:KEY=VALUE` to one package. A key no package declares is an error, not
  silently dropped.
- Values are checked (required, pattern) and written to
  `share/libcvc-deps/<name>/lifecycle.yaml` **before** the hook runs, so a
  failed or interrupted install can still be torn down with the same values.
- Installing again into the same prefix reuses the recorded values (a re-run
  converges the same thing instead of creating a second one) and refuses a
  `--param` that differs from them: uninstall first to change them.
- A failing install hook fails the install. The files stay installed and the
  state is `failed`; re-run the install, or uninstall.

## Uninstall

```bash
cvcpkg uninstall netbox-vm --prefix ./ops            # shows the plan, asks
cvcpkg uninstall netbox-vm --prefix ./ops --dry-run  # shows the plan only
cvcpkg uninstall netbox-vm --prefix ./ops --yes      # no question
```

- On a terminal, every uninstall now asks (default no) after printing what it
  will remove. `-y` / `--yes` skips the question.
- Without a terminal, a package with lifecycle state is refused unless
  `--yes` is given. File-only uninstalls behave as before, so existing scripts
  keep working.
- Hooks run before any file is removed, in reverse of the order the packages
  are named (with `--cascade`, reverse alphabetical). A failing hook
  stops the uninstall with nothing removed (state `uninstall-failed`), so it
  can be re-run once the cause is fixed.

## Writing safe hooks

A prototype recipe that builds a NetBox VM under Incus (kept in the
repository of the project that owns the VM, not in this repository's shared
recipes) was tested end to end with this pattern:

- **Mark what you create.** It sets `user.cvcpkg.owner:
  cvcpkg:<package>:<prefix>` on every Incus project, bridge, ACL and profile
  it creates.
- **Never adopt what you did not create.** The install hook refuses when an
  object with one of its names exists without its marker.
- **Delete only what carries your marker.** The uninstall hook leaves a
  foreign object alone and says so; absent objects are fine, so a re-run
  finishes a partial teardown.
- **Say what is lost.** Its plan lists each instance with its snapshots, the
  profiles, project, ACL and bridge, says the VM's data is lost unless backed
  up, and names the latest backup and what is kept.

## Not done (prototype limits)

- No upgrade hook: `cvcpkg upgrade` replaces the files but does not re-run
  `install`; re-running `cvcpkg install` does.
- `--cascade` runs dependents' hooks too, but not in dependency order
  (dependents before what they depend on); that needs the dependency graph
  uninstall already computes.
- No `cvcpkg status` view of lifecycle state, and no drift check (`plan` is
  the only way to look).
- A source-built package cannot be uninstalled at all (unchanged), so a
  lifecycle package should be published as a bundle.
