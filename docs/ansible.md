# Ansible on the controller

cvcpkg packages an Ansible controller: the machine that runs playbooks. It is
pinned, installs into a prefix like any other package, and runs with no
network access. The first use is FreeIPA policy as code (host groups, HBAC and
sudo rules) with the `freeipa.ansible_freeipa` collection, next to
[freeipa.md](freeipa.md).

| Recipe | Version | What it is |
|---|---|---|
| `ansible-core-cp312`, `ansible-core-cp313` | 2.21.7 | ansible-core, built from the PyPI sdist; `bin/ansible`, `ansible-playbook`, `ansible-galaxy`, `ansible-doc`, ... |
| `resolvelib-cp311` ... `-cp313t` | 1.2.1 | ansible-galaxy's dependency resolver, the one dependency cvcpkg did not already have |
| `ansible-freeipa` | 1.18.0 | the collection `freeipa.ansible_freeipa`, Galaxy's release tarball unchanged, noarch |

jinja2, PyYAML, cryptography and packaging are the existing columns.

Not packaged: the `ansible` community bundle (several hundred collections).
Collections are added one recipe at a time, when something uses them.

## Install

```bash
cvcpkg install ansible-core-cp312 ansible-freeipa --prefix ~/opt/ansible
export PATH="$HOME/opt/ansible/bin:$PATH"
ansible --version
ansible-galaxy collection list
```

The `ansible-*` scripts start with `/usr/bin/env python3.12`, so the prefix's
`bin/` must come first on `PATH` (or `source <prefix>/bin/activate`).

**Versions.** 2.21 is the newest ansible-core line that supports a Python 3.12
controller: 2.22 requires Python 3.13. The generator gives every column of a
package one version, so cp313 has 2.21.7 too.

**Platforms.** The columns are noarch (`platform: any`) with no Windows build:
ansible-core runs as a controller only on POSIX systems (`ansible.utils.display`
imports `fcntl` and `termios`).

**Managed machines** use their own Python. The ansible-freeipa modules run on
the IPA server (or an enrolled client) with that machine's IPA libraries; the
controller needs nothing from FreeIPA.

## Where collections live

A collection package installs into
`<prefix>/share/ansible/collections/ansible_collections/<namespace>/<name>/`,
once for every interpreter column. ansible-core finds it without
configuration:

- each `ansible-core-cpXXX` column ships
  `lib/pythonX.Y/site-packages/cvcpkg-ansible-collections.pth`, one line,
  `../../../share/ansible/collections`;
- Python's `site` adds that directory to `sys.path` at start-up, relative to
  the site-packages directory, so it follows the prefix wherever it is moved;
- ansible-core scans `sys.path` for `ansible_collections` directories
  (`COLLECTIONS_SCAN_SYS_PATH`, on by default).

`ansible-config dump --only-changed` stays empty. The configured paths
(`~/.ansible/collections:/usr/share/ansible/collections` by default) come
before `sys.path`, so a collection there with the same name wins. A tool that
must use the prefix's copy alone sets
`ANSIBLE_COLLECTIONS_PATH=<prefix>/share/ansible/collections`.

Nothing in this setup calls Galaxy. Each collection package's test runs
`ansible-galaxy collection verify --offline`, which checks every installed file
against the collection's own `FILES.json`.

**`verify` and bytecode.** Python writes `__pycache__/` into a collection the
first time Ansible imports something from it. ansible-doc does this with doc
fragments, for example. `verify` then reports that directory as modified
content. So a collection test sets `PYTHONDONTWRITEBYTECODE=1`, because the
builder packs the tree after the test, and verifies last. `ansible-freeipa`
+cvc.1 shipped `plugins/doc_fragments/__pycache__/`, and +cvc.2 does not.
`freeipa-vm policy` also runs Ansible without bytecode. To verify a
collection that has been used, delete its `__pycache__` directories first,
or run Ansible with `PYTHONDONTWRITEBYTECODE=1`.

## Tested

On Ubuntu 24.04 (x86_64), 2026-12-25:

- every column built from its sdist on linux and passed its import check
  (cp313t with the GIL disabled); ansible-core's check covers vault encryption
  (cryptography), YAML, the galaxy resolver (resolvelib) and the `.pth`;
- `ansible-freeipa`'s `test.sh` with ansible-core-cp312: the collection is
  listed and verified, ansible-doc loads the policy modules (108 modules in
  all), a playbook using `ipagroup`, `ipahostgroup`, `ipahbacrule` and
  `ipasudorule` passes `--syntax-check`, and a misspelt module is refused;
- an install from a file catalog inside `unshare -rn` (no network, empty
  cache): `ansible --version`, `ansible-galaxy collection list`, `collection
  verify --offline`, `ansible-doc`, `ansible localhost -m ping`, `pip check`;
  then the prefix was moved and the collection was still found.

## Adding a collection

Write a noarch recipe like `recipes/ansible-freeipa`:

1. `source:` is the Galaxy artifact (`.../collections/artifacts/<ns>-<name>-<ver>.tar.gz`)
   with the sha256 from its Galaxy version record; `strip_components: 0`.
2. `build.sh` copies the tree to
   `share/ansible/collections/ansible_collections/<ns>/<name>/`, all of it, so
   `collection verify` passes.
3. `test.sh` runs with an `ansible-core-cpXXX` build dependency,
   `ANSIBLE_COLLECTIONS_PATH` set to the install dir and
   `PYTHONDONTWRITEBYTECODE=1`. It runs `collection list` and `ansible-doc` of
   the modules you need, then `collection verify --offline` last.
4. A collection that depends on another (MANIFEST.json `dependencies`) gets a
   runtime edge on that collection's recipe.

## Known issues

- With cvcpkg's `openssl` bundle, importing cryptography prints `OpenSSL 3's
  legacy provider failed to load` (every `ansible-*` command shows it). The
  bundle's libcrypto has its builder's temporary `lib/ossl-modules` path built
  in; `legacy.so` is in the prefix. Setting
  `OPENSSL_MODULES=<prefix>/lib/ossl-modules` silences it. This is an openssl
  recipe issue, not ansible's.
