# freeipa-server-vm

`freeipa-vm` instantiates a FreeIPA backend, the access control for machines
(SSH access, HBAC and sudo rules, host enrolment, SSH keys), on any Incus or LXD
host, local or reached over SSH. The runbook is
[docs/freeipa.md](https://github.com/cy-pca/cvcpkg/blob/master/docs/freeipa.md).

```bash
cvcpkg install freeipa-server-vm --prefix ~/opt/freeipa
F=~/opt/freeipa/bin/freeipa-vm      # or recipes/freeipa-server-vm/bin/freeipa-vm in a checkout

$F init lab --domain ipa.lab.example.com --subnet 10.20.30.0/24   # records settings only
$F up lab                     # bridge, project, AlmaLinux 10 VM, ipa-server-install
$F replica lab ipa2           # a second server (CA and DNS too)
$F client lab web1            # an Ubuntu 24.04 VM, enrolled
$F enroll lab admin@db1.example.com --fqdn db1.ipa.lab.example.com   # an existing machine
$F verify lab                 # services, healthcheck, web UI, JSON-RPC
$F backup lab                 # full ipa-backup, pulled here, gpg-encrypted
$F restore-drill lab          # rebuild from code + that backup, isolated, compared, deleted
$F down lab                   # shows what it deletes, asks; deletes only what it created
```

Policy as code (user groups, host groups, HBAC and sudo rules from YAML, with
ansible-freeipa; names under `txwtf-` are refused):

```bash
cvcpkg install ansible-core-cp312 ansible-freeipa --prefix ~/opt/freeipa
$F policy check ./policy      # no deployment needed; the example is share/freeipa-server-vm/policy/example
$F policy plan lab ./policy   # ansible --check --diff: what apply would change
$F policy apply lab ./policy  # a second apply changes nothing
```

State and secrets stay on the controller in `~/.local/share/freeipa-vm/<deployment>/`
(0700; secrets 0600). Nothing secret goes into a recipe, a cloud-init seed that
outlives the first boot, a command line on the controller or host, or a log.

With cvcpkg's lifecycle hooks (cy-pca/cvcpkg#698, a draft), `share/freeipa-server-vm/lifecycle.yaml`
is the recipe block that makes `cvcpkg install --param ...` bring a deployment up
and `cvcpkg uninstall` tear it down after showing the plan.
