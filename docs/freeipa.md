# FreeIPA backend: instantiate, operate, tear down

FreeIPA is how we provide access control for machines: who may SSH to which
host (HBAC), who may run what with sudo, users' SSH public keys, and the host
enrolment that ties a machine to those rules. This runbook covers bringing up
a FreeIPA domain anywhere with the `freeipa-server-vm` package (the
`freeipa-vm` tool), running it, and removing it.

- **Package:** [`recipes/freeipa-server-vm`](../recipes/freeipa-server-vm/), `platform: any`.
  It works installed (`cvcpkg install freeipa-server-vm`) or straight from a checkout
  (`recipes/freeipa-server-vm/bin/freeipa-vm`).
- **What it drives:** an Incus or LXD host, local or over SSH, standalone or a cluster member.
  Other targets (a cloud VM, bare metal) use the same guest scripts; see
  [Other targets](#other-targets-cloud-vms-and-bare-metal).
- **Tested:** see [Test record](#test-record) (Incus 7.8 and an LXD 5.0.13 cluster, December 2026).

## Contents

1. [How it fits together](#how-it-fits-together)
2. [Requirements](#requirements)
3. [Instantiate on an Incus or LXD host](#instantiate-on-an-incus-or-lxd-host)
4. [Replicas](#replicas)
5. [Enrolling machines](#enrolling-machines)
6. [Access policy: HBAC, sudo, SSH keys](#access-policy-hbac-sudo-ssh-keys)
7. [Policy as code: `freeipa-vm policy`](#policy-as-code-freeipa-vm-policy)
8. [Consumers: applications and other services](#consumers-applications-and-other-services)
9. [Secrets](#secrets)
10. [DNS](#dns)
11. [Firewall ports](#firewall-ports)
12. [Isolation and offline operation](#isolation-and-offline-operation)
13. [Backups and the restore drill](#backups-and-the-restore-drill)
14. [Certificates and the CA](#certificates-and-the-ca)
15. [Upgrades](#upgrades)
16. [Teardown](#teardown)
17. [Other targets: cloud VMs and bare metal](#other-targets-cloud-vms-and-bare-metal)
18. [With cvcpkg lifecycle hooks](#with-cvcpkg-lifecycle-hooks)
19. [Design choices](#design-choices)
20. [External identity providers](#external-identity-providers)
21. [Test record](#test-record)

## How it fits together

```
 controller (runs freeipa-vm; holds state + secrets)
   │ ssh / incus|lxc client                 ~/.local/share/freeipa-vm/<deployment>/
   ▼
 hypervisor host (Incus or LXD; may be the controller itself)
   ├── project freeipa-<deployment>          every object marked user.cvcpkg.owner
   ├── bridge fipa-<deployment>  A.B.C.0/24  NAT only while installing; dnsmasq forwards the IPA
   │     │                                    domain to the servers
   │     ├── ipa1  .10   primary: ipa-server-install (CA, DNS)
   │     ├── ipa2  .11   replica: ipa-replica-install (CA, DNS)
   │     └── web1  .20   client:  ipa-client-install (SSSD)
   └── ACL freeipa-<deployment>-ingress     on every VM: in from the /24 and listed sources only,
                                            out to no other private range
```

- **Controller:** the machine where you run `freeipa-vm`. It keeps the deployment's settings,
  the generated passwords, an SSH key into every VM, and the pulled backups. It can be the
  hypervisor host itself.
- **Host:** the Incus or LXD server. freeipa-vm runs `incus`/`lxc` there (over SSH when
  `--host` is given) and keeps a download cache there. No secret is stored on the host
  past a VM's first boot.
- **VMs:** AlmaLinux 10 from AlmaLinux's own GenericCloud image, pinned by sha256 in
  [`images.env`](../recipes/freeipa-server-vm/images.env). Clients default to Ubuntu 24.04.
- **Transport:** SSH only, with the host as jump host when it is remote. Each VM's SSH host key
  is generated on the controller and given to the VM in its cloud-init seed, so the controller
  never trusts a key on first use; after the first boot the seed is removed and cloud-init is
  switched off in the VM.

## Requirements

**Controller:** bash 3.2 or later (macOS's `/bin/bash` will do), OpenSSH (`ssh`, `ssh-keygen`),
`python3`, `gpg` (backups), and `timeout(1)` if present (it bounds each incus/lxc call); for an LXD
host also `genisoimage`, `mkisofs` or `xorriso` (the cloud-init seed ISO).
For `freeipa-vm policy`, also ansible-core and ansible-freeipa
(`cvcpkg install ansible-core-cp312 ansible-freeipa`; see [Policy as code](#policy-as-code-freeipa-vm-policy)).

**Host:** Incus (tested 7.8) or LXD (tested 5.0.13), a storage pool, `curl`, `sha256sum`, `tar`,
`xz`, `python3`. A remote host's login shell must be bash. For a remote host, the controller's
SSH user there must be able to run `incus`/`lxc` (the `incus-admin` or `lxd` group).

**CPU:** the default image is AlmaLinux's **x86_64_v2** build, which runs on any x86-64-v2 CPU
(Sandy Bridge and later). RHEL 10, Rocky 10 and AlmaLinux's plain x86_64 build need
**x86-64-v3** (AVX2, BMI2): on an older host they stop with `Fatal glibc error: CPU does not
support x86-64-v3` or, in the bootloader, an invalid-opcode fault. On a v3 host,
`--image-arch x86_64` uses the v3 build, and `--image ALIAS` any EL10 image you have imported
(Rocky 10, for example).

**Sizes:** a server with the integrated CA wants 2 vCPU, 4 GiB and 20 GiB (the default);
3 GiB is the practical floor. A test client: 1 vCPU, 1 GiB, 10 GiB.

**Why not EL9:** cvcpkg's own CLI and Python need glibc 2.35, which EL9 (2.34) lacks. freeipa-vm
runs cvcpkg only on the controller, so EL9 would work as a FreeIPA guest, but EL10 (FreeIPA
4.13 on AlmaLinux 10.3) is the current release and the default here.

## Instantiate on an Incus or LXD host

### On the local host

```bash
F=recipes/freeipa-server-vm/bin/freeipa-vm      # or <prefix>/bin/freeipa-vm
$F init lab --domain ipa.lab.example.com --subnet 10.20.30.0/24 \
    --admin-email ops@example.com
$F up lab
$F verify lab
```

`init` records settings and touches nothing. `up`:

1. creates project `freeipa-lab` and bridge `fipa-lab` (10.20.30.1, NAT, DHCP above .200),
   refusing a subnet the host already routes, and an existing object without its marker;
2. downloads the pinned AlmaLinux image on the host, checks its sha256, imports it into the
   project;
3. generates the admin, Directory Manager and backup passwords on the controller;
4. creates `ipa1` (10.20.30.10) and waits for SSH with its pinned host key;
5. installs `ipa-server`, `ipa-server-dns`, `ipa-healthcheck`, opens firewalld for
   `freeipa-4`, `dns` and `ssh`, and runs `ipa-server-install --unattended` with the
   integrated CA and DNS;
6. points the bridge's dnsmasq at the IPA DNS for the IPA domain, and saves the CA certificate
   to `<state>/ca.crt`.

It takes about 20 minutes, most of it `ipa-server-install`. `up` is safe to re-run; it
converges.

The web UI is `https://ipa1.ipa.lab.example.com/ipa/ui/` (user `admin`, password in
`<state>/secrets/admin.password`). The host reaches it on the bridge; to reach it from
elsewhere, route to the subnet or use an SSH tunnel through the host.

### On a remote host or a cluster

```bash
$F init lab --host ops@hv1.example.com --domain ipa.lab.example.com --subnet 10.20.30.0/24
$F init lab --host ops@node2.example.com --cli lxc --target node2 --pool bulk \
    --domain ipa.lab.example.com --subnet 10.20.30.0/24
```

- `--host` runs every `incus`/`lxc` call and the image download on that host, and reaches the
  VMs with it as jump host. Secrets still go only from the controller to the VMs.
- On a cluster, pass `--target` (and use that member as `--host`): the bridge is created on
  every member (each member's copy is separate), and every VM is placed on the target, so they
  share one bridge. `--pool` picks the pool if the default project's root pool is not the one
  you want.
- **LXD 5.0** differences, handled automatically: no `cloud-init:config` disk and no 9p for
  EL10's kernel, so every VM gets a NoCloud seed ISO built on the controller, copied to the
  host's cache and removed after the first boot; `lxc console --show-log` does not work for
  VMs (not needed); network ACLs attach to a whole bridge, not to one NIC, so `--ingress-allow`
  covers every VM on the deployment's bridge and the restore drill's ACL sits on its own bridge.
- An LXD host whose image server lacks EL10 is fine: the image comes from AlmaLinux, not from
  the host's image remote.

### On an existing network

`--network NAME --ip ADDRESS` puts the servers on an existing managed network instead of a new
bridge (give `--ip` for each replica and client too). freeipa-vm then never changes that
network, so DNS forwarding for the IPA domain is yours to set up (see [DNS](#dns)), and the
restore drill, which needs its own bridge, is not available.

### On a shared management bridge

`--parent BRIDGE` puts the servers on a host bridge that Incus/LXD doesn't manage, for example a
management network whose bridge each cluster member makes itself and joins to the others by
VXLAN. On such a network the hosts and the VMs reach each other, which VMs on macvlan NICs
can't. freeipa-vm creates nothing on that network and changes nothing there:

```bash
$F init corp --cli lxc --target node1 --pool bulk --domain corp.example.internal --realm CORP.EXAMPLE.INTERNAL \
    --parent br-mgmt --subnet 10.30.0.0/24 --ip 10.30.0.10 --mtu 1450 \
    --egress macvlan:eno3 --forwarder 10.30.0.16 \
    --mac 00:16:3e:aa:00:10 --egress-mac 00:16:3e:aa:01:10
$F up corp
$F replica corp ipa2 --ip 10.30.0.11 --target node2 --mac 00:16:3e:aa:00:11 --egress-mac 00:16:3e:aa:01:11
```

- **Addresses are static.** Each VM's NIC on the bridge gets its `--ip` from the seed's
  cloud-init network config (no DHCP and no gateway on it), matched by MAC. `--subnet` names
  the bridge's /24 and creates nothing. Give `--ip` for every replica and client too.
- **An egress NIC is required**, because there is no NAT window on a bridge freeipa-vm doesn't
  manage: `--egress macvlan:IFACE` or `--egress network:NAME`. It is a second NIC, configured by
  DHCP, for packages, time and updates; its DHCP brings the default route and the resolver.
  `server-install.sh` and `replica-install.sh` put it in firewalld's `drop` zone, so the
  servers answer only on the bridge.
- **MACs** are random (00:16:3e:...) unless `--mac` and `--egress-mac` give them. Give them to
  reserve the egress NIC's address, and its name, in an external DHCP server before `up`.
  `freeipa-vm status` lists every VM's MACs and cluster member.
- **Servers on several cluster members:** `--target` on `replica` and `client` places that VM on
  another member. The bridge must exist on that member too. The deployment's `--target` is the
  default.
- **Left to you:** no ACL (`--isolate` and `--ingress-allow` are refused; firewalld on the
  servers filters), and DNS forwarding for the IPA domain in the network's own resolver (see
  [DNS](#dns)).
- **The restore drill** still works: it creates its own isolated bridge, named `fipa-<deployment>d0`
  after the deployment rather than the shared bridge, on `--drill-subnet` (default: the /24 after
  `--subnet`).

### Settings

`freeipa-vm help` lists every `init` option. The ones you are most likely to change:

| Option | Default | |
|--------|---------|--|
| `--domain` | (required) | the IPA DNS domain; use a subdomain of one you own, e.g. `ipa.example.com` |
| `--realm` | domain upper-cased | |
| `--server` | `ipa1` | the primary's host name |
| `--dns yes\|no` | yes | integrated DNS (BIND) |
| `--ca yes\|no` | yes | integrated CA (Dogtag); `no` is CA-less with your own certificates (`--certs DIR`) |
| `--forwarder` | the bridge's gateway | repeatable |
| `--dnssec-validation` | no with the bridge forwarder (dnsmasq strips DNSSEC), else yes | |
| `--cpu --memory --disk` | 2, 4GiB, 20GiB | per server |
| `--nat install\|on` | install | NAT on the bridge only while packages install, or always |
| `--isolate yes\|no` | yes (with a created bridge) | the ACL on every VM: in from the deployment's /24 and `--ingress-allow` only; no egress to other private ranges |
| `--ingress-allow` | none | `CIDR[:tcp/636,...]`, repeatable: sources the ACL also admits |
| `--bind-account` | none | repeatable: read-only LDAP system accounts `up` creates (for applications) |

The settings live in `<state>/deployment.env`; `up`, `replica` and `client` read them.

## Replicas

```bash
$F replica lab ipa2          # 10.20.30.11, CA and DNS replica
```

The replica joins with a **one-time password**: the primary runs `ipa host-add ipa2... --random`
and adds the host to `ipaservers`, and the replica runs `ipa-replica-install --password <OTP>`
(enrolment and promotion in one). The admin password never reaches the replica. With
`--ca yes` the replica is also a CA (two CA servers: the CA survives losing one), and with
`--dns yes` a DNS server. Afterwards the bridge forwards the IPA domain to both.

Two servers is the minimum for HA; FreeIPA recommends at most four replication agreements per
server and that every server has at least two.

## Enrolling machines

A machine is enrolled with a one-time password from the primary, so it never sees an admin
credential.

```bash
$F client lab web1                                   # a new Ubuntu 24.04 VM on the bridge
$F client lab old1 --image images:ubuntu/22.04/cloud # another release
$F enroll lab ops@db1.example.com --fqdn db1.ipa.lab.example.com --ip 192.0.2.7
```

- `client` creates a VM and enrols it. `enroll` enrols an existing machine over your own SSH
  setup (the user needs sudo); it adds the servers to its `/etc/hosts` and passes them to
  `ipa-client-install --server`, so the machine need not resolve the IPA domain.
- The guest script, [`guest/client-install.sh`](../recipes/freeipa-server-vm/guest/client-install.sh),
  also works by hand on any machine (it is the `ipa-client-enroll` helper):

  ```bash
  admin$ ipa host-add web2.ipa.lab.example.com --random          # prints the OTP
  root@web2# OTP='...' FQDN=web2.ipa.lab.example.com DOMAIN=ipa.lab.example.com \
             REALM=IPA.LAB.EXAMPLE.COM bash client-install.sh
  ```

- It supports Ubuntu and Debian (`freeipa-client` from the distribution) and RHEL-family systems
  (`ipa-client`). Enrolment configures SSSD (users, groups, HBAC, sudo rules), sshd's
  `AuthorizedKeysCommand /usr/bin/sss_ssh_authorizedkeys` (SSH keys from IPA), Kerberos, the host
  keytab, `/etc/ipa/ca.crt`, and home directories at first login.
- To un-enrol: `ipa-client-install --uninstall` on the machine, then `ipa host-del` on a server.

## Access policy: HBAC, sudo, SSH keys

Run ipa commands as admin on the primary with `freeipa-vm admin` (a script on stdin, or one
command after `--`). The admin password goes over SSH stdin to `kinit`; it is never in a
command line. To keep groups, host groups and rules in Git instead, see
[Policy as code](#policy-as-code-freeipa-vm-policy); people and their keys stay with `admin`
(or txwtf).

```bash
$F admin lab <<'EOF'
# people and their keys
ipa user-add alice --first=Alice --last=Ops --shell=/bin/bash --sshpubkey="ssh-ed25519 AAAA... alice"
ipa group-add ops
ipa group-add-member ops --users=alice
# which machines
ipa hostgroup-add web
ipa hostgroup-add-member web --hosts=web1.ipa.lab.example.com
# who may log in where: turn off the default allow-everything rule first
ipa hbacrule-disable allow_all
ipa hbacrule-add ops-ssh-web
ipa hbacrule-add-user ops-ssh-web --groups=ops
ipa hbacrule-add-host ops-ssh-web --hostgroups=web
ipa hbacrule-add-service ops-ssh-web --hbacsvcs=sshd
ipa hbactest --user=alice --host=web1.ipa.lab.example.com --service=sshd
# what they may run: a sudo rule, AND an HBAC rule for the sudo services
ipa sudorule-add ops-sudo-web --cmdcat=all --runasusercat=all --runasgroupcat=all
ipa sudorule-add-user ops-sudo-web --groups=ops
ipa sudorule-add-host ops-sudo-web --hostgroups=web
ipa sudorule-add-option ops-sudo-web --sudooption='!authenticate'
ipa hbacrule-add ops-sudo-web
ipa hbacrule-add-user ops-sudo-web --groups=ops
ipa hbacrule-add-host ops-sudo-web --hostgroups=web
ipa hbacrule-add-service ops-sudo-web --hbacsvcs=sudo --hbacsvcs=sudo-i
ipa hbactest --user=alice --host=web1.ipa.lab.example.com --service=sudo
EOF
```

- **Disable `allow_all` before relying on HBAC.** A new domain lets every user log in everywhere.
  With `allow_all` disabled, add a rule for admins too, or keep a local break-glass account.
- **HBAC governs every PAM service, sudo included.** With `allow_all` disabled, a sudo rule alone
  is not enough: sudo fails with `PAM account management error: Permission denied` until an HBAC
  rule allows the `sudo` (and `sudo-i`) services for those users on those hosts. (Tested: see
  [Test record](#test-record).)
- `!authenticate` is for users without IPA passwords (key-only); drop it to make sudo ask for
  the user's IPA password.
- **SSSD caches policy.** HBAC rules apply within seconds. A *new* sudo rule reaches a client at
  SSSD's next smart refresh (`ldap_sudo_smart_refresh_interval`, 15 minutes by default): a
  lookup refreshes only rules the client already has, so neither `sss_cache -E` nor restarting
  `sssd` makes it appear sooner (both tested). To apply one at once, reset the client's cache:
  `systemctl stop sssd; rm -f /var/lib/sss/db/cache_* /var/lib/sss/mc/*; systemctl start sssd`.
  Rules that exist before a machine enrols apply from its first login.
- Users' SSH keys come from IPA at each login (`sss_ssh_authorizedkeys`); host keys enrolled
  machines publish in IPA can be trusted by clients through `/var/lib/sss/pubconf/known_hosts`.

## Policy as code: `freeipa-vm policy`

`freeipa-vm admin` with an `ipa ...` script changes the domain once. `freeipa-vm policy` keeps
user groups, host groups, HBAC and sudo rules in a directory of YAML files, in Git, and brings the
domain in line with it using ansible-freeipa's modules (`ipagroup`, `ipahostgroup`, `ipahbacrule`,
`ipasudorule`, ...), run from the controller:

```bash
cvcpkg install freeipa-server-vm ansible-core-cp312 ansible-freeipa --prefix ~/opt/freeipa
F=~/opt/freeipa/bin/freeipa-vm

$F policy check ./policy                 # read and check the files; no deployment, no server
$F policy plan lab ./policy              # what apply would change (ansible --check --diff)
$F policy apply lab ./policy             # make the changes; a second apply changes nothing
```

- **Where Ansible comes from.** freeipa-vm uses the `ansible-playbook` in its own prefix, then
  the one on `PATH`, or `FREEIPA_VM_ANSIBLE_BIN` (a `bin/` directory). With a cvcpkg prefix it
  uses only that prefix's collections (`share/ansible/collections`), so another copy in
  `~/.ansible` cannot stand in for the pinned one. See [ansible.md](ansible.md).
- **Who changes what.** policy owns what its files name. txwtf pushes people and its own
  `txwtf-`-prefixed groups, host group and rules (txwtf's FreeIPA design, D1 and D5, in
  `docs/roadmap/FREEIPA_INTEGRATION.md`); people are never created by policy.
- **The admin password never reaches Ansible.** freeipa-vm runs `kinit admin` on the server with
  the password on SSH stdin (as `admin` does), into a ticket cache in `/run/freeipa-vm` (tmpfs,
  root only, at most one hour). The modules use that ticket. The cache is destroyed when the run
  ends, whether it succeeds or fails. Nothing is written to the playbook, its variables, the
  inventory or the logs.
- **The server is reached as `ssh` and `freeipa-vm ssh` reach it:** root, the deployment's key,
  its pinned host keys, the hypervisor host as jump host when it is remote.
  `--on NAME` picks another server (default: the primary). Replication takes the change to the rest.

### The policy directory

Every `*.yaml` / `*.yml` file directly in the directory is read. Each file maps kinds to lists of
objects, and a kind may be split across files. The shipped example is
`share/freeipa-server-vm/policy/example/` (`recipes/freeipa-server-vm/policy/example/` in a checkout):

```yaml
# groups.yaml
groups:
  - name: ops
    description: Operators, with sudo on the web servers
    user: [alice]
# hostgroups.yaml
hostgroups:
  - name: web
    host: [web1.ipa.example.internal]
# hbac.yaml
hbacrules:
  - name: allow_all            # FreeIPA's allow-everything rule: off once the rules below exist
    enabled: false
  - name: admins-everywhere
    group: [admins]
    hostcategory: all
    servicecategory: all
  - name: ops-web
    group: [ops]
    hostgroup: [web]
    hbacsvc: [sshd, sudo, sudo-i]
  - name: pushed-ops-web       # txwtf's group, granted by policy
    group: [txwtf-ops]
    hostgroup: [web]
    hbacsvc: [sshd]
# sudo.yaml
sudorules:
  - name: ops-all-web
    group: [ops]
    hostgroup: [web]
    cmdcategory: all
    runasusercategory: all
    runasgroupcategory: all
    sudooption: ["!authenticate"]
```

| Kind | Module | Keys besides `name` and `state` |
|---|---|---|
| `groups` | `ipagroup` | `description`, `nonposix`; members `user`, `group` |
| `hostgroups` | `ipahostgroup` | `description`; members `host`, `hostgroup` |
| `hbacsvcs` | `ipahbacsvc` | `description` |
| `hbacsvcgroups` | `ipahbacsvcgroup` | `description`; members `hbacsvc` |
| `sudocmds` | `ipasudocmd` | `description` (the name is the command's path) |
| `sudocmdgroups` | `ipasudocmdgroup` | `description`; members `sudocmd` |
| `hbacrules` | `ipahbacrule` | `description`, `usercategory`, `hostcategory`, `servicecategory`, `enabled`; members `user`, `group`, `host`, `hostgroup`, `hbacsvc`, `hbacsvcgroup` |
| `sudorules` | `ipasudorule` | `description`, `usercategory`, `hostcategory`, `cmdcategory`, `runasusercategory`, `runasgroupcategory`, `order`, `enabled`; members `user`, `group`, `host`, `hostgroup`, `allow_sudocmd`, `deny_sudocmd`, `allow_sudocmdgroup`, `deny_sudocmdgroup`, `runasuser`, `runasgroup`, `sudooption` |

- **A member list given is made exact:** members not in it are removed, including ones added by
  hand in FreeIPA. A list left out is not touched.
- **`state: absent` deletes** an object (it takes no other keys).
- **Objects dropped from the files are left alone:** there is no pruning. Delete something by
  marking it `absent`, apply, then drop it.
- **`enabled: false|true`** disables or enables a rule. It runs after every rule exists, so
  `allow_all` goes off only once its replacements are in place.
- **Order of a run:** objects, then their members (a group may contain a group defined later),
  then rules, then enabling and disabling, then deletions, rules first.
- **Values are data:** a `{{ ... }}` in a policy file is kept as text, never run as a template.

**Refused by `check`, `plan` and `apply`, before anything reaches a server:**
- any name under `txwtf-`, in any case;
- names under each `--protect PREFIX`, or a file's `protected_prefixes: [...]`, for another
  instance's `freeipa.name_prefix`;
- FreeIPA's built-in groups (`admins`, `ipausers`, `editors`, `trust admins`) and host group
  (`ipaservers`);
- anything but `enabled` on the built-in HBAC rules `allow_all` and `allow_systemd-user`;
- deleting FreeIPA's default HBAC services;
- unknown kinds and keys, values of the wrong shape, and a name defined twice.

Members may name protected objects: `group: [txwtf-ops]` in a policy rule grants txwtf's group
access, and changes the rule, not the group. `policy check` needs no deployment, so a policy
repository can run it in CI.

### Plan, apply and what to expect

- `plan` is `ansible-playbook --check --diff`. It prints each object that would change, once per
  step (a new group shows up when it is created and again when its members are set), and ends
  `policy plan: N change(s) to make` or `no changes`. Most ansible-freeipa modules report that
  an object would change without printing a diff.
- `apply` prints the objects it changed. A second `apply` with the same files ends
  `no changes; the domain already matches`.
- Each plan and apply is logged in `logs/<time>-policy-plan.log` / `-policy-apply.log`.
- The same caching applies as for hand-made rules ([Access policy](#access-policy-hbac-sudo-ssh-keys)):
  HBAC changes reach clients within seconds. A *new* sudo rule reaches a client at SSSD's next
  smart refresh, or at once after that client's cache reset.

## Consumers: applications and other services

FreeIPA is also a plain LDAP directory, so an application (NetBox with django-auth-ldap, say) can
bind to it directly and mirror its groups.

```bash
$F init lab ... --bind-account netbox --ingress-allow 192.0.2.10/32:tcp/636   # up creates the account
$F bind-account lab netbox             # or later: uid=netbox,cn=sysaccounts,cn=etc,<base>; read-only
$F connection lab --out ~/handoff/lab --bind netbox
$F ldap-check lab --bind netbox --from ssh:ops@app1.example.com   # as that application would
```

- `ldap-check` runs on the application's machine (or a client VM): it binds over LDAPS
  with the bind account, checking the server certificate against the IPA CA and the server's
  name, finds a user, and checks its groups through `memberOf`. It adds the servers to that
  machine's `/etc/hosts` if their names do not resolve there.
- The application's address must be admitted: `--ingress-allow <its /32>:tcp/636` (or `set` +
  `up` later). If its own network is locked down too, it needs an egress allow to the server's
  /32 on tcp/636.

- `bind-account` creates (or re-keys) an LDAP **system account**: a bind DN that can read users
  and groups but is not a user (no login, no Kerberos principal, no password expiry). Its
  password is generated into `secrets/bind-<name>.password`.
- `connection` writes a directory (0700, files 0600) for a consumer: `freeipa.env` (domain,
  realm, servers and their addresses, base DN, users/groups DNs, `ldaps://` URIs, the web UI,
  JSON-RPC and login URLs), `ca.crt`, and with `--bind NAME` the bind DN and a copy of its
  password. `--with-admin` adds the admin password: for a scratch test domain only.
- **Directory layout for LDAP clients** (django-auth-ldap and the like): users are
  `uid=<name>,cn=users,cn=accounts,<base>` (`inetOrgPerson`/`posixAccount`); groups are
  `cn=<name>,cn=groups,cn=accounts,<base>` with `member` attributes (`groupOfNames` plus
  `nestedGroup`), so `NestedGroupOfNamesType` works; users carry `memberOf`, including
  indirect membership. Use LDAPS (636) or StartTLS (389) with `ca.crt`.
- **JSON-RPC:** `POST /ipa/session/login_password` (form `user`, `password`; header
  `Referer: https://<server>/ipa`), then `POST /ipa/session/json` with the session cookie.
  A service that changes IPA objects should have its own user in a role with only the privileges
  it needs, not admin.

## Secrets

| Secret | Where | Made by | Used for |
|--------|-------|---------|----------|
| admin password | `secrets/admin.password` | `up` | `kinit admin`, the web UI, the API |
| Directory Manager password | `secrets/dm.password` | `up` | `ipa-restore`, low-level LDAP repair |
| backup passphrase | `secrets/backup.passphrase` | `up` | gpg encryption of pulled backups |
| bind passwords | `secrets/bind-<name>.password` | `bind-account` | LDAP consumers |
| controller SSH key | `secrets/ssh/id_ed25519` | `up` | root SSH into the VMs |
| VM host keys | `secrets/ssh/host-<vm>` | `create` | deleted after the VM's first boot |

- The state directory is `$FREEIPA_VM_HOME/<deployment>` (default
  `~/.local/share/freeipa-vm/<deployment>`), mode 0700; every secret is 0600, 32 random letters
  and digits, with no trailing newline.
- **Never:** in a recipe, a command line on the controller or the host, an environment sent over
  SSH, a log, or a message. A step that needs one sends it over SSH stdin to
  `/run/freeipa-vm/secrets.env` in the VM (tmpfs, 0600), and the guest script deletes it as soon
  as it has read it. Inside the VM, `ipa-server-install` and friends take the passwords as
  arguments for the length of the install (root only, on a fresh VM); they mask them in their
  logs.
- **The cloud-init seed** holds no password. It holds the VM's SSH host private key, which is
  why it is removed (and `cloud-init` disabled) after the first boot; the hypervisor's admin can
  read a VM's disk anyway.
- **Password manager:** set `FREEIPA_VM_SECRET_HOOK` to an executable; it is run as
  `hook store <deployment> <name> <file>` after each secret is created, for example:

  ```bash
  #!/bin/sh
  # store each new freeipa-vm secret in pass(1)
  [ "$1" = store ] && pass insert -m "freeipa/$2/$3" <"$4" >/dev/null
  ```

- **Rotating** the admin password: `ipa passwd admin` (or the web UI), then write the new one to
  `secrets/admin.password`. The Directory Manager password: `ipa-dm-password` (FreeIPA 4.13 docs),
  then the file. Old backups need the DM password they were made with: keep it beside them.

## DNS

FreeIPA needs forward and reverse records for its servers and SRV records
(`_ldap._tcp`, `_kerberos._udp`, ...) that clients use to find them.

1. **Integrated DNS (default, `--dns yes`).** The servers run BIND and are authoritative for the
   IPA domain (and the reverse zone). Clients must resolve the domain through them:
   - **On freeipa-vm's bridge:** the bridge's dnsmasq forwards the IPA domain to the servers, so
     every VM on it resolves it with its DHCP-given resolver. Nothing else to do.
   - **Delegated subzone (production):** make the IPA domain a subdomain of a zone you run, e.g.
     `ipa.example.com`, and delegate it in the parent: `ipa NS ipa1.ipa.example.com.` and
     `ipa NS ipa2.ipa.example.com.`, with glue A records for both. Then every resolver finds the
     IPA domain and its SRV records. With a DNSSEC-signed parent, add the DS record IPA shows
     (`ipa dnszone-show --all`), or leave the subzone unsigned.
   - **Conditional forwarding:** if delegation is not possible, forward the IPA domain to the
     servers on the resolvers your machines use (as the bridge's dnsmasq does).
   - Forwarders for everything else: `--forwarder` (default the bridge gateway). freeipa-vm turns
     off DNSSEC validation when forwarding to the bridge's dnsmasq, which does not pass DNSSEC
     records; with a validating upstream, use `--dnssec-validation yes`.
2. **No integrated DNS (`--dns no`).** Your DNS must carry the records. After `up`, print them
   with `freeipa-vm admin lab -- ipa dns-update-system-records --dry-run` and add them; or rely on
   explicit servers: `enroll` passes `--server` and writes `/etc/hosts`.

Never use a domain that someone else's DNS answers for (e.g. the bare company domain an Active
Directory or Microsoft 365 tenant already owns): pick a subdomain.

## Firewall ports

The servers run firewalld with services `freeipa-4`, `dns` (with integrated DNS) and `ssh`.

| Port | Proto | Service | Who needs it |
|------|-------|---------|--------------|
| 80, 443 | TCP | HTTP/HTTPS (web UI, JSON-RPC, OCSP/CRL, enrolment) | clients, admins, consumers |
| 389 | TCP | LDAP (StartTLS) | clients, consumers |
| 636 | TCP | LDAPS | consumers |
| 88 | TCP+UDP | Kerberos | clients |
| 464 | TCP+UDP | kpasswd | clients |
| 53 | TCP+UDP | DNS (integrated DNS) | clients, resolvers |
| 22 | TCP | SSH (administration) | the controller |
| 8443 | TCP | Dogtag (CA) | other servers only (replication of the CA uses 443 since 4.x) |

Between servers: all of the above (replication is LDAP on 389). Clients never need anything from
each other. `--ingress-allow` adds an Incus/LXD ACL on the servers' NICs that admits the
deployment's own subnet (the host included) and only the sources you list, for example
`--ingress-allow 192.0.2.10/32:tcp/636` for one application's LDAPS. (On Incus it sits on the
servers' NICs; on LXD 5.0, on the whole bridge.) Change it later with
`freeipa-vm set lab INGRESS_ALLOW="..."` and `freeipa-vm up lab`.

## Isolation and offline operation

With a bridge freeipa-vm creates (the default), two things keep a deployment to itself on a
shared host:

- **NAT only while installing (`--nat install`, the default).** The bridge masquerades only while
  `up`, `replica` or `client` install packages, then freeipa-vm turns NAT off again; the VMs are
  offline the rest of the time. DNS still works offline (the bridge's dnsmasq on the host forwards
  the IPA domain to the servers and everything else to the host's resolver). For maintenance
  (`dnf upgrade`), open and close it by hand: `freeipa-vm nat lab open`, then `freeipa-vm nat lab
  close`. `--nat on` keeps NAT on. The alternative, a local package mirror reachable on the
  bridge, is not built in; the install-window approach needs nothing on the host.
- **The isolation ACL (`--isolate yes`, the default).** Every VM's NIC (on LXD 5.0, the bridge) gets
  the deployment's ACL: ingress is admitted from the deployment's own /24 (the host's address
  there included) and from `--ingress-allow` entries only; egress to every other private (RFC 1918),
  shared (100.64.0.0/10) and link-local range is rejected, so the servers can reach their own
  /24 and, while NAT is open, the internet, but no other network on the host.
- **Time:** offline VMs keep the host's time through the paravirtual clock, but chrony has no
  sources. For production, point chrony at an NTP server the VMs may reach (Kerberos needs clocks
  within five minutes).
- **Adding a consumer later:** `freeipa-vm set lab INGRESS_ALLOW="192.0.2.10/32:tcp/636"` and
  `freeipa-vm up lab` rebuild the ACL; nothing else changes.
- The integrated DNS serves its own domain. The bridge's dnsmasq keeps its own `dns.domain`
  (`incus` or `lxd` by default) and only forwards the IPA domain; freeipa-vm never takes over a
  bridge's domain.

## Backups and the restore drill

```bash
$F backup lab                    # full ipa-backup now; pulled here, gpg AES256
$F schedule-backups lab          # systemd timer on the server: daily 03:15, keep 7
$F pull-backups lab              # copy any server backups not yet here
$F restore-drill lab             # rebuild a server from code + the latest backup, compare, delete
```

- `ipa-backup` (full) **stops IPA's services on that server for a minute or two**. With a replica,
  freeipa-vm backs up the newest replica so the primary keeps serving (`--on NAME` to choose).
- A full backup holds the CA's and Kerberos' private keys. On the server it stays in
  `/var/lib/ipa/backup` (root only). The off-host copy is the controller's job: `backup` and
  `pull-backups` stream it over SSH into gpg (symmetric AES256, passphrase in
  `secrets/backup.passphrase`) and write a sha256 beside it in `<state>/backups/`. Copy those
  files anywhere; they are useless without the passphrase, which must be kept somewhere else
  as well (a password manager).
- **Off-host on a schedule:** the server's timer makes the backups; a controller timer pulls them.
  `share/freeipa-server-vm/systemd/freeipa-vm-pull-backups@.{service,timer}` are user units for
  that (`systemctl --user enable --now freeipa-vm-pull-backups@lab.timer`, after fixing the
  path in `ExecStart`).
- **Restore drill:** `restore-drill` proves the backup restores, with nothing but this code and the
  backup. It creates a second bridge (the next /24, `--drill-subnet`), puts an ACL on it that
  rejects all traffic to and from the deployment's subnet (the restored server has the live
  server's FQDN and replication agreements, and must never reach them), checks that isolation
  before restoring, creates a VM with the backed-up server's FQDN, installs the same packages,
  restores with `ipa-restore` and the Directory Manager password, and compares users, groups,
  hosts, host groups, HBAC rules, sudo rules and services with the counts recorded at backup
  time, plus a search of the CA's certificates. Then it deletes the VM, bridge and ACL (`--keep`
  keeps them; a failed drill keeps them for inspection, and `--cleanup` deletes them).
- **Restoring onto another address** (the drill, or a rebuild elsewhere): `ipa-restore` puts back
  the backed-up `/etc/hosts`, which maps the server's FQDN to its *old* address, and SSSD's Kerberos
  locator remembers the old KDC address. The CA then cannot reach its own LDAP (`pki-tomcatd` times
  out at start) and `kinit` finds no KDC. `guest/restore.sh` maps the FQDN to the new address,
  clears SSSD's `kdcinfo` files and restarts IPA and SSSD.
- **A real restore** (the server is lost): bring up a VM with the same FQDN and IPA version
  (`freeipa-vm up` after `down` keeps the state directory, or by hand), copy the backup into
  `/var/lib/ipa/backup/`, decrypt it, run `ipa-restore`, then re-initialise the other servers from
  it (`ipa-replica-manage re-initialize --from <restored>`). If any replica survives, it is usually
  better to promote a new replica from it than to restore.

## Certificates and the CA

- **Automatic renewal:** certmonger on each server renews the HTTP, LDAP, Kerberos (PKINIT) and
  Dogtag subsystem certificates before they expire (two-year lifetimes by default). Check with
  `getcert list` (every request `MONITORING`) and `ipa-healthcheck --source ipahealthcheck.ipa.certs`.
- **The CA renewal server:** one server renews the CA's own subsystem certificates
  (`ipa config-show | grep 'CA renewal'`). Before removing it, move the role:
  `ipa config-mod --ca-renewal-master-server=ipa2...`.
- **The CA certificate** lasts 20 years by default. To renew it early or switch to an external CA:
  `ipa-cacert-manage renew [--external-ca]`, then `ipa-certupdate` on every server and client.
- **If certificates have already expired** (a server left off for months): `ipa-cert-fix` on that
  server, then restart it; see FreeIPA's "Recovering from expired certificates".
- **CA-less deployments** (`--ca no`) renew nothing: replace the HTTP and LDAP certificates with
  `ipa-server-certinstall` before they expire.
- Clients get the CA certificate at enrolment (`/etc/ipa/ca.crt`) and after a CA change with
  `ipa-certupdate`.

## Upgrades

- **Network:** with `--nat install`, open NAT for the window (`freeipa-vm nat lab open`) and close it
  afterwards (`freeipa-vm nat lab close`).
- **Within a release** (AlmaLinux 10.x updates): `dnf update` on one server at a time, replicas first,
  then the primary. The package scripts run `ipa-server-upgrade`. Check `ipactl status` and
  `ipa-healthcheck` before moving to the next. Take a backup first.
- **Version skew:** servers may run different FreeIPA minor versions while you roll, but finish the
  roll; a server's data is only migrated forward.
- **To a new OS major release:** do not upgrade in place. Add replicas on the new release
  (`freeipa-vm replica` with `--image` pointing at it), move the CA renewal role and DNS, then
  retire the old servers with `ipa server-del` and delete their VMs.
- **The pinned image** in `images.env` is only the starting point of a new VM; every VM still
  takes current packages from AlmaLinux's repositories. When AlmaLinux drops the pinned build
  from its mirror, update the file name and sha256 from a GPG-verified `CHECKSUM` and bump the
  recipe's `cvc_revision`.
- **Clients:** `ipa-client` and SSSD update with the client's OS.

## Teardown

```bash
$F plan lab              # read-only: what down would delete
$F down lab              # shows the plan, asks (default no); -y/--yes to skip the question
$F down lab --purge      # also deletes the state directory: secrets and every backup
```

`down` deletes only objects carrying this deployment's `user.cvcpkg.owner` marker: the instances
in the project, its images, the project, the ACLs, the bridges, and the seed cache on the host. An
object with one of its names but someone else's marker (or none) is reported and left alone; a
project that holds a foreign instance is kept. Without `--purge`, the state directory stays, so
`freeipa-vm up` rebuilds the same domain name with the same passwords (a new, empty domain; use
a backup to get its contents back). Without a terminal, `down` refuses unless `--yes` is given.
Enrolled machines outside the deployment keep their configuration and stop authenticating:
un-enrol them first.

## Other targets: cloud VMs and bare metal

The guest scripts are plain bash for EL10 (servers) and Ubuntu/Debian/RHEL (clients), take their
settings as environment variables and their secrets on stdin, and know nothing of Incus. Another
target needs only what the Incus layer provides:

1. **A machine** with AlmaLinux 10 (or Rocky/RHEL 10 on x86-64-v3), a fixed address and a name in
   the IPA domain. In a cloud, launch AlmaLinux's official image with the controller's SSH key
   for root (or a sudo user); on bare metal, a minimal install.
2. **Run the server script over SSH**, as freeipa-vm does:

   ```bash
   printf 'ADMIN_PASSWORD=%q\nDM_PASSWORD=%q\n' "$(cat admin.password)" "$(cat dm.password)" |
       ssh root@ipa1 'umask 077; mkdir -p /run/freeipa-vm; cat > /run/freeipa-vm/secrets.env'
   { printf 'export %q\n' FQDN=ipa1.ipa.example.com DOMAIN=ipa.example.com REALM=IPA.EXAMPLE.COM \
         IP=192.0.2.10 SETUP_DNS=yes SETUP_CA=yes FORWARDERS=192.0.2.1 DNSSEC=yes
     cat guest/server-install.sh; } | ssh root@ipa1 bash -s
   ```

   `guest/replica-install.sh` and `guest/client-install.sh` work the same way, with `OTP` in the
   secrets file.
3. **Networking** is the target's: security groups or a host firewall for the
   [ports](#firewall-ports), and [DNS](#dns) delegation.
4. **Host keys:** in a cloud, compare the host key with the one the provider prints on the
   console before trusting it; do not put a host private key in cloud user-data, which other
   processes in the VM can read from the metadata service.

A provider module for freeipa-vm (create a machine, give it a seed, delete it) would sit beside
`lib/host.sh`; the commands above it (`up`, `replica`, `client`, `backup`, `down`) would not change.
None is written yet; OpenTofu (packaged in cvcpkg) is the obvious way to drive a cloud.

## With cvcpkg lifecycle hooks

cvcpkg's [lifecycle-hooks prototype](https://github.com/cy-pca/cvcpkg/pull/698) (a draft, not
merged) lets a package's install create things outside the prefix and its uninstall remove them
after showing the damage. `share/freeipa-server-vm/lifecycle.yaml` is this recipe's `lifecycle:`
block; it stays out of `recipe.yaml` until hooks land, because the recipe schema refuses an unknown
key. With hooks:

```bash
cvcpkg install freeipa-server-vm --prefix ./ops \
    --param deployment=lab --param domain=ipa.lab.example.com --param subnet=10.20.30.0/24 \
    --param replicas=ipa2
cvcpkg uninstall freeipa-server-vm --prefix ./ops      # prints the plan, asks; --yes to skip
```

The hooks (`libexec/freeipa-server-vm/{install,plan,uninstall}.sh`) call the same freeipa-vm
commands (`init` + `up` + `replica` + `verify`; `plan`; `down --yes`), and mark every object
`cvcpkg:freeipa-server-vm:<prefix>`. The deployment's state stays in `FREEIPA_VM_HOME` (param
`state_dir`), outside the prefix, so uninstalling keeps secrets and backups unless `purge=yes`.

## Design choices

- **`ipa-server-install` and friends, not ansible-freeipa.** ansible-freeipa's `ipaserver`,
  `ipareplica` and `ipaclient` roles drive the same installer code. For bringing up a domain they
  add a controller-side Ansible (ansible-core and its Python stack, which cvcpkg would have to
  package) and an inventory, and buy nothing the unattended installers lack: three commands with
  `--unattended` are the whole install. ansible-freeipa's value is in the other modules
  (`ipauser`, `ipagroup`, `ipahbacrule`, `ipasudorule`, ...) for keeping **policy** as code, and
  that is what `freeipa-vm policy` uses, with ansible-core and ansible-freeipa from cvcpkg on the
  controller ([Policy as code](#policy-as-code-freeipa-vm-policy)).
- **AlmaLinux's GenericCloud image, not the hypervisor's image server.** It is the vendor's build,
  pinned by a sha256 from its GPG-signed CHECKSUM, works on Incus, LXD, libvirt and clouds alike,
  and boots on x86-64-v2. (As built on 2026-12-18, images.linuxcontainers.org's
  `almalinux/10` VM image, labelled x86_64_v2, carried an x86_64 (v3) grub that faults with an
  invalid opcode on pre-Haswell CPUs, and its incus-agent could not listen on vsock under
  SELinux; LXD's image server has no EL10 at all.)
- **SSH, not the Incus agent**, so the same code drives local and remote hosts and machines that
  are not ours, and works on LXD 5.0, where EL10 cannot mount the agent's 9p drive. Client images
  from images.linuxcontainers.org ship without an SSH server, so the seed installs
  `openssh-server`, and leaves root with no usable password rather than a locked one (that
  image's sshd refuses a locked account even with a key).
- **One-time passwords for replicas and clients**, so only the primary ever holds the admin
  password, and only for `kinit`.
- **Marking, never adopting**, as the NetBox VM prototype for lifecycle hooks did: an existing
  object without our marker stops the run.
- **The incus/lxc client never inherits stdin.** `init`, `project create` and `network create` read a
  YAML config from stdin when it is not a terminal, so under a CI step or a caller's open pipe they
  wait forever. freeipa-vm gives them `/dev/null`, and passes stdin only to the calls that read it
  (`edit`, `config set KEY -`).

## External identity providers

FreeIPA 4.10 and later can let users authenticate through an external OAuth 2.0 identity provider
(`ipa idp-add --provider microsoft|google|github|keycloak|okta ...`, then
`ipa user-mod <user> --user-auth-type=idp --idp=<name>`), using the OAuth 2.0 device authorization
grant (RFC 8628): at a terminal login the user gets a code to approve in a browser, and FreeIPA
issues the Kerberos ticket. An organisation that keeps identities in Microsoft Entra ID could thus
keep FreeIPA as the source of host, HBAC and sudo policy while Entra ID stays the source of
authentication. This is the only Entra ID path: FreeIPA's trusts (`ipa trust-add`) are for Active
Directory forests, and Entra ID is not one. It is an option to evaluate, not something freeipa-vm configures: it needs an app
registration in the tenant with the device-code flow allowed, a decision on how users are created
in IPA (they still need IPA entries, uids and group membership), and a review against the
organisation's security policy before production use.

## Test record

Tested on 2026-12-22 with made-up data and test domains only (`*.internal`), on two hosts whose
CPUs lack AVX2 (x86-64-v2 only), from one controller. Every object was deleted afterwards.

| | Incus 7.8, local (Ubuntu 24.04 host, Xeon Ivy Bridge) | LXD 5.0.13 cluster member over SSH (Ubuntu 22.04 host, Xeon E5-2660) |
|--|--|--|
| `up` (primary, CA + DNS) | 29 min 42 s; re-run converges in 55 s | 32 min 49 s (VM via a seed ISO, reached through the host as jump host) |
| `verify` | web UI 200, `login_password` 200, JSON-RPC `ping` "IPA server version 4.13.4. API version 2.257", `user_find`, on both servers | same, run on the host |
| client enrol | Ubuntu 24.04, freeipa-client 4.11.1, 10 min 8 s | Ubuntu 22.04, freeipa-client 4.9.8, 8 min 42 s |
| HBAC (`allow_all` off) | alice and bob log in; carol refused (`pam_sss(sshd:account): Access denied`) | same |
| sudo | alice `(ALL : ALL) NOPASSWD: ALL`, `sudo -n id -u` = 0; bob refused | same |
| SSH keys from IPA | keys only in IPA (`sss_ssh_authorizedkeys`), no `~/.ssh` on the client | same |
| replica | 26 min 59 s; topology segment ipa1 ↔ ipa2; replica given its own DNA range | 31 min 57 s; idempotent re-run |
| backup | full `ipa-backup` on the replica, 1 min 31 s, 2.8 MB gpg; timer + `pull-backups` | taken on the replica |
| restore drill | PASSED: users, groups, hosts, host groups, HBAC rules, sudo rules, services match; CA answers; isolation checked first | PASSED, same checks |
| secrets | 0 of 4 generated secrets in controller logs, instance configs, guest `/var/log`, `/var/lib/cloud`, `/etc/cloud`, `/root`, `/home`, the journal or the host cache | 0 of 3, same places |
| teardown | `down --yes --purge` 8.8 s: no project, bridge, ACL, route or state left; other projects untouched | 1 min 13 s: both members clean, the other 88 instances unchanged |

Also tested: the cvcpkg lifecycle-hooks path (#698's code, recipe plus `lifecycle.yaml`):
`cvcpkg install --param ...` brought up a verified server in 30 min 8 s, a changed `--param` was
refused, uninstall without a terminal printed the plan and refused, and `uninstall --yes` deleted
everything in 4.8 s. An LDAP consumer (a scratch NetBox with django-auth-ldap) bound with a
`bind-account` over LDAPS with the CA checked, mapped a nested group through `memberOf`, and was
refused for a user outside its login group. Second round (same day, on the Incus host, after adding isolation and LDAP consumers; the defaults
are now `--nat install --isolate yes`):

- `up` with `--bind-account netbox --ingress-allow <app VM>/32:tcp/636`: 31 min 26 s; NAT went on for
  the install and off after it; healthcheck "No issues found"; bind account created; CA saved.
- Offline afterwards: NAT off, DNS still resolves external names, the internet is unreachable, all
  nine IPA services run.
- Isolation, from an application VM on another bridge: tcp/636 open; 443, 389, 22, 88 refused. From
  the server: other private ranges refused (another bridge, `incusbr0`), its own gateway reachable.
- `ldap-check --bind netbox` from that application VM and from an enrolled client: LDAPS bind with
  the certificate checked against the IPA CA and the server name; the test user's `memberOf`
  lists its direct groups and the parent of a nested one, all `groupOfNames` under
  `cn=groups,cn=accounts`.
- `client` during a NAT window (7 min 36 s), NAT off afterwards. No secret found on any VM or on the
  application machine; teardown 5.6 s.

**Policy as code** (2026-12-26, Incus host). Deployment `poltest`: a new project and bridge,
the default `--nat install --isolate yes`, `up` 31 min 24 s, Ubuntu 24.04 client `web1`. Ansible was
`ansible-core-cp312` 2.21.7 and `ansible-freeipa` 1.18.0, installed from a file catalog. People
alice, bob, carol and dave were made with `admin`. Stand-ins for txwtf's objects were made the
same way: group `txwtf-ops` (dave), host group `txwtf-machines`, HBAC rule `txwtf-m1`. The policy
was the shipped example with `web1` in the domain.

- A policy naming `txwtf-ops` as a group was refused before any server was contacted; no ticket
  cache was made on the server.
- `plan` before the first apply listed 12 changes and changed nothing: no group `ops`, and
  `allow_all` still enabled.
- `apply`: 12 changes in 56 s. `allow_all` went off after the new rules existed.
- After a cache reset on `web1`:
  - alice (ops) logs in, and `sudo -n id -u` = 0;
  - bob (devs) logs in, and sudo is refused;
  - carol is refused (`pam_sss(sshd:account): Access denied`);
  - dave (in `txwtf-ops`, granted by the policy rule `pushed-ops-web`) logs in, and sudo is refused.
- A second `apply`, and a `plan`: no changes.
- Drift: carol was added to `ops` by hand. `plan` showed 1 change (`ops`), and `apply` put the
  members back to alice.
- `state: absent` on `devs-web` and `devs` deleted both; bob was refused afterwards, and a repeat
  apply made no changes.
- txwtf's stand-ins were unchanged: their `--all --raw` show output matched before and after,
  apart from `memberOf`, which IPA sets on `txwtf-ops` when a rule grants it.
- Nothing was left behind:
  - no ticket cache or admin ticket on the server after each run;
  - the admin password was in 0 files in the controller's `logs/` and `ansible/`;
  - on both VMs it was in 0 files under `/root /tmp /var/tmp /var/log /run /home /etc`.
- Teardown `down --yes --purge`: 7 s, nothing left.

Not tested: CA-less installs (`--ca no`), `--dns no`,
RHEL-family clients, `enroll` of a machine that is not a VM of ours, x86-64-v3 images, a real
(non-drill) restore.
