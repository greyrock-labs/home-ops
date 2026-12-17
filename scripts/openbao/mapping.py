#!/usr/bin/env python3
"""Generate mapping.yaml: every 1Password value an automated consumer reads, and its kv/ path.

The rule (docs/plan.md, "Layout in OpenBao"), per field, by who reads it:

- a fixed admin path (ADMIN below) wins;
- written by a PushSecret: kv/cluster-push/<item>;
- read by an ExternalSecret: kv/cluster/<item> (a Docker host that reads it too gets that one
  path in its policy);
- read by one Docker host's stacks: kv/hosts/<host>/<item>; by several: kv/shared/<item>;
- read only by one host's playbook: kv/ansible/<host>/<item>; by several: kv/shared/<item>;
- read only on the workstation: kv/workstation/<item>.

The playbooks and the workstation run with the owner's login, so they never decide a path that a
machine consumer also reads. Item names are slugged (lowercase, anything else to `-`). Under a
per-host prefix the host's name is dropped from the item slug and from field names
(`Google Trust Services - EAB` field `dns-01 hmac` becomes
kv/hosts/dns-01/google-trust-services-eab key `hmac`).

An ExternalSecret's `dataFrom.extract` takes every field, so such an item maps `*`: every field
of the item, keyed by its label. Otherwise only the referenced fields are mapped; the copy tool
names (labels only) the fields it leaves behind.

Sources: docker/*/.doco-cd.yaml (op:// references, and kv: ones of a host already moved, traced
back through the committed mapping.yaml), the playbooks' `op read` and their kv: references
given to inject.py (rendered per inventory host, kv: ones traced back the same way), kubernetes/talos/*.j2, the ExternalSecrets and PushSecrets as flate renders
them (onepassword-connect references, and openbao ones of a namespace already moved, traced
back through the committed mapping.yaml like the kv: ones), and EXTRA below. Item vaults for ExternalSecrets follow the onepassword-connect store's
priority (Kubernetes, then Infrastructure - Automation), so the generator needs the item titles
of those vaults: `--titles FILE` (JSON lines {vault: [titles]}) or, without it, `op item list`
through OP (default op-sa), titles only.

Usage, from the repository root:
  scripts/openbao/mapping.py [--titles FILE] [--externalsecrets FILE] [--check]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import jinja2
import yaml

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "scripts/openbao/mapping.yaml"
STORE = "onepassword-connect"
BAO_STORE = "openbao"
STORE_VAULTS = ["Kubernetes", "Infrastructure - Automation"]

# Fixed paths under kv/admin/ (docs/plan.md, "Restricted paths"): no agent policy reads them.
ADMIN = {
    ("Infrastructure", "talos"): "admin/talos",
    ("Kubernetes", "Kanidm (admin)"): "admin/kanidm-admin",
    ("Kubernetes", "Kanidm (idm_admin)"): "admin/kanidm-idm-admin",
    # The dotfiles' sops age keys (dot_config/sops/age/private_keys.txt.tmpl), by UUID there.
    ("roomryqkfvyrxb2pvzu7ut7ufu", "7sqhfckjsg7bqzy6tabdp364ia"): "admin/sops-age-keys",
}

# Read outside this repository's automation, on the workstation.
EXTRA = [
    # mise's GitHub token (dotfiles: dot_config/mise/config.toml.tmpl, secrets.env.toml.tmpl).
    ("Developer", "GitHub - Mise", "password", "workstation", "dotfiles: mise"),
    # Decrypts the Fluxer backups during a restore (docker/fluxer/README.md).
    ("Docker", "Fluxer Backups - age", "password", "workstation", "docker/fluxer/README.md"),
    ("roomryqkfvyrxb2pvzu7ut7ufu", "7sqhfckjsg7bqzy6tabdp364ia", "age_keys.txt", "workstation",
     "dotfiles: sops age keys"),
]

# Not copied: they end with 1Password (docs/plan.md, "Layout in OpenBao"), or are not secret.
SKIP_ITEMS = {("Kubernetes", "1Password Connect")}
SKIP_ITEM_PATTERNS = [("Infrastructure", re.compile(r"1Password - Doco-CD - .+"))]
SKIP_FIELDS = {("Developer", "Personal SSH Key", "public key")}

OP_REF = re.compile(r"op://([^/'\"\n]+)/([^/'\"\n]+)/([^'\"\n]+?)(?=['\"\s]|$)")
KV_REF = re.compile(r"kv:kv:([^:]+):([^:]+)")
# In a template, a reference ends at whitespace or a quote (scripts/openbao/inject.py).
TALOS_KV_REF = re.compile(r"kv:kv:([^:\s'\"]+):([^:\s'\"]+)")


def skipped(vault: str, item: str, field: str = "") -> bool:
    if (vault, item) in SKIP_ITEMS or (vault, item, field) in SKIP_FIELDS:
        return True
    return any(v == vault and p.fullmatch(item) for v, p in SKIP_ITEM_PATTERNS)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def host_forms(host: str) -> list[str]:
    return sorted({host, host.replace("-", "_"), host.replace("_", "-")}, key=len, reverse=True)


def strip_host(text: str, host: str, sep: str) -> str:
    """Drop a host's name from the start or end of a name ("dns-01 hmac", "x_dns_01")."""
    for form in host_forms(host):
        for pattern in (rf"^{re.escape(form)}[ _-]+(.+)$", rf"^(.+?)[ _-]+{re.escape(form)}$"):
            m = re.match(pattern, text, re.IGNORECASE)
            if m:
                return m.group(1)
    return text


class Refs:
    def __init__(self) -> None:
        # (vault, item) -> field -> set of consumers; consumer origins for the review.
        self.fields: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        self.origins: dict[tuple[str, str], set[str]] = defaultdict(set)

    def add(self, vault: str, item: str, field: str, consumer: str, origin: str) -> None:
        if skipped(vault, item, field):
            return
        self.fields[(vault, item)][field].add(consumer)
        self.origins[(vault, item)].add(origin)


def moved_refs() -> dict[tuple[str, str], tuple[str, str, str]]:
    """kv path and key -> (vault, item, field), from the mapping.yaml committed now.

    A host moved to OpenBao (stage 6) references kv:kv:<path>:<key>; its 1Password origin is
    only in the mapping, so it is read back from there and the mapping stays as copied."""
    if not OUT.exists():
        return {}
    out = {}
    for entry in yaml.safe_load(OUT.read_text())["items"]:
        vault, item = entry["op"].split("/", 1)
        for label, target in entry["fields"].items():
            if label == "*":
                out[(target, "*")] = (vault, item, "*")
            else:
                path, key = target.rsplit(":", 1)
                out[(path, key)] = (vault, item, label)
    return out


def moved_origin(moved: dict, path: str, key: str) -> tuple[str, str, str] | None:
    """(vault, item, field) of kv/<path> key <key> in the committed mapping, or None."""
    if (path, key) in moved:
        return moved[(path, key)]
    if (path, "*") in moved:
        return moved[(path, "*")][:2] + (key,)
    return None


def docker_refs(refs: Refs) -> None:
    moved = moved_refs()
    for f in sorted(REPO.glob("docker/*/.doco-cd.yaml")):
        host = f.parent.name
        for doc in yaml.safe_load_all(f.read_text()):
            for value in ((doc or {}).get("external_secrets") or {}).values():
                m = OP_REF.fullmatch(value)
                if m:
                    refs.add(*m.groups(), f"host:{host}", str(f.relative_to(REPO)))
                    continue
                k = KV_REF.fullmatch(value)
                if not k:
                    sys.exit(f"{f.relative_to(REPO)}: {value!r} is neither op:// nor kv:kv:…")
                origin = moved_origin(moved, *k.groups())
                if not origin:
                    sys.exit(f"{f.relative_to(REPO)}: {value!r} is not in mapping.yaml")
                refs.add(*origin, f"host:{host}", str(f.relative_to(REPO)))


def loop_refs(node: dict, ref: str) -> list[str]:
    """ref with each loop entry put in for `{{ item }}` / `{{ item.key }}`, or ref alone."""
    if "{{ item" not in ref:
        return [ref]
    out = []
    for entry in node.get("loop") or []:
        key = entry["key"] if isinstance(entry, dict) else entry
        out.append(ref.replace("{{ item.key }}", key).replace("{{ item }}", key))
    return out


def ansible_refs(refs: Refs) -> None:
    """The playbooks' reads, rendered per inventory host: `op read 'op://…'` in a shell task, or
    (stage 9) a `kv:kv:<path>:<key>` reference given on stdin to a command task that runs
    scripts/openbao/inject.py, read back through the committed mapping like docker_refs."""
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    moved = moved_refs()
    for play in sorted(REPO.glob("ansible/*/playbook.yaml")):
        inv = play.parent / "inventory.yaml"
        hosts = (yaml.safe_load(inv.read_text())["all"]["hosts"] if inv.exists()
                 else {play.parent.name: {}})
        templates: list[str] = []
        kv_templates: list[str] = []

        def walk(node: object, loop: list | None = None) -> None:
            if isinstance(node, dict):
                command = node.get("ansible.builtin.command")
                if command is not None and "inject.py" in json.dumps(command):
                    stdin = command.get("stdin") if isinstance(command, dict) else None
                    if not isinstance(stdin, str):
                        sys.exit(f"{play}: an inject.py task without a kv:kv: reference on stdin")
                    kv_templates.extend(loop_refs(node, stdin))
                shell = node.get("ansible.builtin.shell")
                if isinstance(shell, str) and "op read" in shell:
                    m = re.search(r"op read '(op://[^']+)'", shell)
                    if not m:
                        sys.exit(f"{play}: cannot read the op reference in {shell!r}")
                    templates.extend(loop_refs(node, m.group(1)))
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(yaml.safe_load(play.read_text()))
        for host, hostvars in hosts.items():
            for t in templates:
                ref = env.from_string(t).render(inventory_hostname=host, **(hostvars or {}))
                m = OP_REF.fullmatch(ref)
                if not m:
                    sys.exit(f"{play}: {ref!r} is not an op:// reference")
                refs.add(*m.groups(), f"ansible:{host}", str(play.relative_to(REPO)))
            for t in kv_templates:
                ref = env.from_string(t).render(inventory_hostname=host, **(hostvars or {}))
                k = KV_REF.fullmatch(ref)
                if not k:
                    sys.exit(f"{play}: {ref!r} is not a kv:kv:<path>:<key> reference")
                origin = moved_origin(moved, *k.groups())
                if not origin:
                    sys.exit(f"{play}: {ref!r} is not in mapping.yaml")
                refs.add(*origin, f"ansible:{host}", str(play.relative_to(REPO)))


def talos_refs(refs: Refs) -> None:
    """kv:kv: references (stage 8), read back through the committed mapping; op:// is refused,
    since inject.py would leave it in the render."""
    moved = moved_refs()
    for f in sorted(REPO.glob("kubernetes/talos/*.j2")):
        text, origin_file = f.read_text(), str(f.relative_to(REPO))
        m = OP_REF.search(text)
        if m:
            sys.exit(f"{origin_file}: {m.group(0)!r}: Talos renders through inject.py, use kv:kv:…")
        for m in TALOS_KV_REF.finditer(text):
            origin = moved_origin(moved, *m.groups())
            if not origin:
                sys.exit(f"{origin_file}: {m.group(0)!r} is not in mapping.yaml")
            refs.add(*origin, "talos", origin_file)


def store_vault(item: str, vaults: dict[str, set[str]]) -> str:
    for v in STORE_VAULTS:
        if item in vaults.get(v, set()):
            return v
    sys.exit(f"ExternalSecret item {item!r} is in none of {STORE_VAULTS}")


def cluster_refs(refs: Refs, objects: list[dict], vaults: dict[str, set[str]]) -> None:
    """onepassword-connect references by item title; openbao ones (moved in stage 7, ExternalSecrets
    and PushSecrets) by kv path, read back through the committed mapping so it stays as copied."""
    moved = moved_refs()

    def bao(name: str, path: str, key: str) -> tuple[str, str, str]:
        origin = moved_origin(moved, path, key) if key != "*" else moved.get((path, "*"))
        if not origin:
            sys.exit(f"{name}: openbao {path!r} {key!r} is not in mapping.yaml")
        return origin

    for o in objects:
        spec, name = o["spec"], f"{o['kind']} {o['metadata'].get('namespace', '')}/{o['metadata']['name']}"
        if o["kind"] == "ExternalSecret":
            default = (spec.get("secretStoreRef") or {}).get("name")
            for d in spec.get("data") or []:
                store = ((d.get("sourceRef") or {}).get("storeRef") or {}).get("name", default)
                r = d["remoteRef"]
                if store == STORE:
                    item = r["key"]
                    refs.add(store_vault(item, vaults), item, r.get("property") or "password", "cluster", name)
                elif store == BAO_STORE:
                    if not r.get("property"):
                        sys.exit(f"{name}: an openbao reference without property returns the whole secret")
                    refs.add(*bao(name, r["key"], r["property"]), "cluster", name)
            for d in spec.get("dataFrom") or []:
                source = d.get("sourceRef") or {}
                if "generatorRef" in source:
                    continue
                store = (source.get("storeRef") or {}).get("name", default)
                if store not in (STORE, BAO_STORE):
                    continue
                if "extract" not in d:
                    sys.exit(f"{name}: a dataFrom without extract is not mapped")
                item = d["extract"]["key"]
                if store == STORE:
                    refs.add(store_vault(item, vaults), item, "*", "cluster", name)
                else:
                    refs.add(*bao(name, item, "*"), "cluster", name)
        elif o["kind"] == "PushSecret":
            stores = {s.get("name") for s in spec.get("secretStoreRefs") or []}
            if stores & {STORE, BAO_STORE} and len(stores) > 1:
                sys.exit(f"{name}: a PushSecret to more than one store is not mapped")
            for d in spec.get("data") or []:
                r = d["match"]["remoteRef"]
                if STORE in stores:
                    item = r["remoteKey"]
                    refs.add(store_vault(item, vaults), item, r.get("property") or "password", "push", name)
                elif BAO_STORE in stores:
                    if not r.get("property"):
                        sys.exit(f"{name}: an openbao push without property replaces the whole secret")
                    refs.add(*bao(name, r["remoteKey"], r["property"]), "push", name)


def destination(vault: str, item: str, field: str, consumers: set[str]) -> tuple[str, str]:
    """(path, key) for one field; key "*" for every field of the item."""
    hosts = sorted(c.split(":", 1)[1] for c in consumers if c.startswith("host:"))
    plays = sorted(c.split(":", 1)[1] for c in consumers if c.startswith("ansible:"))
    if (vault, item) in ADMIN:
        return ADMIN[(vault, item)], field
    if "push" in consumers:
        return f"cluster-push/{slug(item)}", field
    if "cluster" in consumers:
        return f"cluster/{slug(item)}", field
    for group, prefix in ((hosts, "hosts"), (plays, "ansible")):
        if len(group) == 1:
            host = group[0]
            return f"{prefix}/{host}/{slug(strip_host(item, host, ' - ')) or slug(item)}", strip_host(field, host, " ")
        if group:
            return f"shared/{slug(item)}", field
    if "workstation" in consumers:
        return f"workstation/{slug(item)}", field
    sys.exit(f"{vault}/{item}/{field}: no consumer decides a path ({sorted(consumers)})")


def build(refs: Refs) -> dict:
    items, seen, pushed = [], {}, set()
    for (vault, item), fields in sorted(refs.fields.items()):
        every = fields.get("*", set())
        mapped = {}
        for field, consumers in sorted(fields.items()):
            path, key = destination(vault, item, field, consumers | every)
            if key != "*" and every:
                star_path, _ = destination(vault, item, "*", every)
                if path != star_path:
                    sys.exit(f"{vault}/{item}: field {field!r} would leave the item's path {star_path}")
                continue  # carried by "*"
            if ":" in path or ":" in key:
                sys.exit(f"{vault}/{item}/{field}: ':' cannot appear in a kv: reference")
            other = seen.setdefault((path, key), (vault, item, field))
            if other != (vault, item, field):
                sys.exit(f"{path}:{key} would hold both {other} and {(vault, item, field)}")
            mapped[field] = f"{path}:{key}" if key != "*" else path
            if "push" in consumers:
                pushed.add(path)
        owners = {p.split(":")[0] for p in mapped.values()}
        for p in owners:
            prev = seen.setdefault((p, None), (vault, item))
            if prev != (vault, item):
                sys.exit(f"kv/{p} would hold fields of both {prev} and {(vault, item)}")
        items.append({
            "op": f"{vault}/{item}",
            "fields": mapped,
            "used_by": sorted(refs.origins[(vault, item)]),
        })
    return {"items": items, "external_secrets_targets": sorted(pushed)}


def load_titles(path: str | None, op: str) -> dict[str, set[str]]:
    vaults: dict[str, set[str]] = {}
    if path:
        for line in Path(path).read_text().splitlines():
            for v, titles in json.loads(line).items():
                vaults[v] = set(titles)
        return vaults
    for v in ["Kubernetes", "Infrastructure - Automation", "Docker", "Infrastructure", "Developer"]:
        out = subprocess.run([op, "item", "list", "--vault", v, "--format", "json"],
                             check=True, capture_output=True, text=True).stdout
        vaults[v] = {i["title"] for i in json.loads(out)}
    return vaults


def render_cluster(path: str | None) -> list[dict]:
    if path:
        return json.loads(Path(path).read_text())
    out = subprocess.run(
        ["mise", "x", "--", "flate", "build", "all", "--path", "./kubernetes/flux/cluster",
         "--only-kinds", "ExternalSecret,PushSecret", "-o", "json", "--no-progress"],
        cwd=REPO, check=True, capture_output=True, text=True).stdout
    return json.loads(out)


HEADER = """\
# Every 1Password value an automated consumer reads, and where it lives in OpenBao's kv/ mount.
# Generated by scripts/openbao/mapping.py (rule in its docstring); do not edit by hand.
# fields: <1Password field label>: <kv path>:<key>, or "*": <kv path> for every field of the
# item, keyed by label. external_secrets_targets: paths the copy tool marks
# managed-by=external-secrets so PushSecrets may overwrite them.
---
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--titles", help="JSON lines {vault: [titles]}; default: op item list")
    ap.add_argument("--externalsecrets", help="flate's JSON render of ExternalSecrets and PushSecrets")
    ap.add_argument("--op", default=os.environ.get("OP", "op-sa"))
    ap.add_argument("--check", action="store_true", help="fail if mapping.yaml is not current")
    args = ap.parse_args()

    vaults = load_titles(args.titles, args.op)
    refs = Refs()
    docker_refs(refs)
    ansible_refs(refs)
    talos_refs(refs)
    cluster_refs(refs, render_cluster(args.externalsecrets), vaults)
    for vault, item, field, consumer, origin in EXTRA:
        refs.add(vault, item, field, consumer, origin)

    text = HEADER + yaml.safe_dump(build(refs), sort_keys=False, allow_unicode=True, width=200)
    if args.check:
        if OUT.read_text() != text:
            sys.exit(f"{OUT.relative_to(REPO)} is not current: run scripts/openbao/mapping.py")
        return
    OUT.write_text(text)
    n = len(yaml.safe_load(text)["items"])
    print(f"wrote {OUT.relative_to(REPO)}: {n} items")


if __name__ == "__main__":
    main()
