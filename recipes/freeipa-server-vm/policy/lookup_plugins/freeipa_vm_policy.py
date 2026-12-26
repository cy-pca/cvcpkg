# freeipa-vm policy: read and check a policy directory before anything touches
# the server.  Used by policy/site.yml as query('freeipa_vm_policy', DIR,
# protect=[...]); runs on the controller, in ansible's own interpreter.
# The format is in docs/freeipa.md, "Policy as code".
"""Read a freeipa-vm policy directory and refuse what policy must not do.

Every ``*.yaml`` / ``*.yml`` file in the directory (not its subdirectories) is
a mapping of kinds to lists of objects; lists of a kind are joined across
files.  The result is one mapping, kind -> objects, with ``state`` filled in.

Refused, naming the file:
  * an unknown kind or key, a key of the wrong shape, a duplicate name;
  * a name under a protected prefix (``txwtf-`` always: txwtf owns those
    objects, see txwtf's FreeIPA design D1/D5), whatever the case;
  * FreeIPA's built-in groups and host group, and anything but
    ``enabled: true|false`` on the built-in HBAC rules;
  * ``state: absent`` for FreeIPA's default HBAC services.

Members may name protected objects: a rule granting ``txwtf-ops`` changes the
rule, not the group.
"""

from __future__ import annotations

import os

import yaml
from ansible.errors import AnsibleError
from ansible.plugins.lookup import LookupBase

# kind -> (keys holding a list of names, keys holding one scalar, allowed states)
_CATEGORY = ("usercategory", "hostcategory")
KINDS = {
    "hbacsvcs": ((), ("description",), ("present", "absent")),
    "hbacsvcgroups": (("hbacsvc",), ("description",), ("present", "absent")),
    "sudocmds": ((), ("description",), ("present", "absent")),
    "sudocmdgroups": (("sudocmd",), ("description",), ("present", "absent")),
    "groups": (("user", "group"), ("description", "nonposix"), ("present", "absent")),
    "hostgroups": (("host", "hostgroup"), ("description",), ("present", "absent")),
    "hbacrules": (
        ("user", "group", "host", "hostgroup", "hbacsvc", "hbacsvcgroup"),
        ("description", "servicecategory", "enabled") + _CATEGORY,
        ("present", "absent"),
    ),
    "sudorules": (
        (
            "user",
            "group",
            "host",
            "hostgroup",
            "allow_sudocmd",
            "deny_sudocmd",
            "allow_sudocmdgroup",
            "deny_sudocmdgroup",
            "runasuser",
            "runasgroup",
            "sudooption",
        ),
        (
            "description",
            "cmdcategory",
            "runasusercategory",
            "runasgroupcategory",
            "order",
            "enabled",
        )
        + _CATEGORY,
        ("present", "absent"),
    ),
}
ALWAYS_PROTECTED = ("txwtf-",)
BUILTIN_GROUPS = {"admins", "ipausers", "editors", "trust admins"}
BUILTIN_HOSTGROUPS = {"ipaservers"}
BUILTIN_HBACRULES = {"allow_all", "allow_systemd-user"}
# FreeIPA 4.13's default HBAC services (ipa hbacsvc-find on a new domain).
DEFAULT_HBACSVCS = {
    "crond",
    "ftp",
    "gdm",
    "gdm-password",
    "gssftp",
    "kdm",
    "login",
    "proftpd",
    "pure-ftpd",
    "sshd",
    "su",
    "su-l",
    "sudo",
    "sudo-i",
    "systemd-user",
    "vsftpd",
}


def _err(where, msg):
    raise AnsibleError(f"policy: {where}: {msg}")


def _check_entry(where, kind, entry, protect):
    lists, scalars, states = KINDS[kind]
    if not isinstance(entry, dict):
        _err(where, f"each {kind} entry is a mapping with a name")
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        _err(where, f"a {kind} entry has no name")
    here = f"{where}: {kind} {name!r}"
    unknown = sorted(set(entry) - set(lists) - set(scalars) - {"name", "state"})
    if unknown:
        _err(here, f"unknown key(s) {', '.join(unknown)}")
    for prefix in protect:
        if name.lower().startswith(prefix.lower()):
            _err(here, f"names under {prefix!r} are not policy's to manage (protected prefix)")
    out = {"name": name, "state": entry.get("state", "present")}
    if out["state"] not in states:
        _err(here, f"state must be one of {', '.join(states)}")
    for k in lists:
        if k in entry:
            v = entry[k]
            if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
                _err(here, f"{k} is a list of names")
            out[k] = v
    for k in scalars:
        if k in entry:
            v = entry[k]
            if k in ("enabled", "nonposix"):
                if not isinstance(v, bool):
                    _err(here, f"{k} is true or false")
            elif k == "order":
                if not isinstance(v, int) or isinstance(v, bool):
                    _err(here, "order is an integer")
            elif not isinstance(v, str):
                _err(here, f"{k} is a string")
            out[k] = v
    if out["state"] == "absent" and len(out) > 2:
        _err(here, "an absent object takes no other keys")
    low = name.lower()
    if kind == "groups" and low in BUILTIN_GROUPS:
        _err(here, "FreeIPA's built-in groups are not managed by policy")
    if kind == "hostgroups" and low in BUILTIN_HOSTGROUPS:
        _err(here, "FreeIPA's built-in host groups are not managed by policy")
    if kind == "hbacrules" and low in BUILTIN_HBACRULES and set(entry) - {"name", "enabled"}:
        _err(here, "a built-in HBAC rule takes only enabled: true|false")
    if kind == "hbacsvcs" and low in DEFAULT_HBACSVCS and out["state"] == "absent":
        _err(here, "FreeIPA's default HBAC services are not deleted by policy")
    return out


def load_policy(directory, protect=()):
    """The checked policy in *directory*: {kind: [entry, ...]} for every kind."""
    if not os.path.isdir(directory):
        _err(directory, "not a directory")
    files = sorted(
        f
        for f in os.listdir(directory)
        if f.endswith((".yaml", ".yml")) and os.path.isfile(os.path.join(directory, f))
    )
    if not files:
        _err(directory, "no .yaml or .yml files")
    protect = tuple(dict.fromkeys((*ALWAYS_PROTECTED, *protect)))
    raw = []
    for f in files:
        path = os.path.join(directory, f)
        with open(path, encoding="utf-8") as fh:
            try:
                doc = yaml.safe_load(fh)
            except yaml.YAMLError as e:
                _err(f, f"not YAML: {e}")
        if doc is None:
            continue
        if not isinstance(doc, dict):
            _err(f, "a policy file is a mapping of kinds to lists")
        extra = doc.get("protected_prefixes", [])
        if not isinstance(extra, list) or not all(isinstance(p, str) and p for p in extra):
            _err(f, "protected_prefixes is a list of name prefixes")
        protect = tuple(dict.fromkeys((*protect, *extra)))
        raw.append((f, doc))
    policy = {kind: [] for kind in KINDS}
    seen = {}
    for f, doc in raw:
        for kind, entries in doc.items():
            if kind == "protected_prefixes":
                continue
            if kind not in KINDS:
                _err(f, f"unknown kind {kind!r} (known: {', '.join(KINDS)})")
            if not isinstance(entries, list):
                _err(f, f"{kind} is a list")
            for entry in entries:
                e = _check_entry(f, kind, entry, protect)
                key = (kind, e["name"].lower())
                if key in seen:
                    _err(f, f"{kind} {e['name']!r} is already defined in {seen[key]}")
                seen[key] = f
                policy[kind].append(e)
    policy["protected_prefixes"] = list(protect)
    policy["files"] = files
    return policy


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        if len(terms) != 1:
            raise AnsibleError("freeipa_vm_policy takes one policy directory")
        return [load_policy(terms[0], kwargs.get("protect") or ())]
