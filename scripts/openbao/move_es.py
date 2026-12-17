#!/usr/bin/env python3
"""Move one namespace's ExternalSecrets from onepassword-connect to openbao (the move off 1Password Connect).

For every file under kubernetes/apps/<namespace>/ that names onepassword-connect, each
top-level ExternalSecret document is rewritten by mapping.yaml: the store becomes openbao,
remoteRef.key an item title becomes cluster/<path> with the kv key as property (a missing
property was the 1Password store's `password`), dataFrom.extract.key becomes cluster/<path>.
The ExternalSecrets in a HelmRelease's app-template values (`values.externalSecrets.<name>`, the
same spec) are rewritten the same way. An ExternalSecret that reads a PushSecret's target
(external_secrets_targets) is left as it is: it moves with its PushSecret. Anything else naming
onepassword-connect (a PushSecret, other HelmRelease values) is reported as left.

  scripts/openbao/move_es.py <namespace>           rewrite the files, print the plan as JSON
  scripts/openbao/move_es.py <namespace> --dry-run print the plan, write nothing

The plan: moved ExternalSecrets with their target Secret (null for a HelmRelease's, which the
chart names), the mapping items to verify
(copy_items.py verify), and what was left. Text is edited in place, line by line, so
formatting and comments stay; mapping.py --check proves every new reference afterwards.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
MAPPING = REPO / "scripts/openbao/mapping.yaml"
OLD, NEW = "onepassword-connect", "openbao"
STORE_VAULTS = ["Kubernetes", "Infrastructure - Automation"]
SEP = re.compile(r"(?m)^---[ \t]*$")


def load_mapping() -> tuple[dict[str, dict], set[str]]:
    m = yaml.safe_load(MAPPING.read_text())
    by_op = {e["op"]: e for e in m["items"]}
    return by_op, set(m.get("external_secrets_targets") or [])


def item_for(title: str, by_op: dict[str, dict]) -> dict:
    for vault in STORE_VAULTS:
        if f"{vault}/{title}" in by_op:
            return by_op[f"{vault}/{title}"]
    sys.exit(f"item {title!r} is in mapping.yaml under none of {STORE_VAULTS}")


def target(entry: dict, label: str) -> tuple[str, str]:
    fields = entry["fields"]
    if label in fields:
        path, key = fields[label].rsplit(":", 1)
        return path, key
    if "*" in fields:
        return fields["*"], label
    sys.exit(f"{entry['op']}: field {label!r} is not in mapping.yaml")


def star_path(entry: dict) -> str:
    if "*" in entry["fields"]:
        return entry["fields"]["*"]
    paths = {v.rsplit(":", 1)[0] for v in entry["fields"].values()}
    if len(paths) != 1:
        sys.exit(f"{entry['op']}: dataFrom.extract over several kv paths {sorted(paths)}")
    return paths.pop()


def replace_once(text: str, pattern: str, repl, what: str) -> str:
    new, n = re.subn(pattern, repl, text, count=1, flags=re.M)
    if n != 1:
        sys.exit(f"cannot find {what}")
    return new


def move_doc(text: str, doc: dict, by_op: dict, pushed: set[str]) -> tuple[str, dict | None, str | None]:
    spec, name = doc["spec"], doc["metadata"]["name"]
    if (spec.get("secretStoreRef") or {}).get("name") != OLD:
        return text, None, f"ExternalSecret {name}: default store is not {OLD}"
    edits, items, paths = [], set(), set()
    for d in spec.get("data") or []:
        if d.get("sourceRef"):
            return text, None, f"ExternalSecret {name}: a per-data sourceRef, left for a hand edit"
        r = d["remoteRef"]
        entry = item_for(r["key"], by_op)
        path, key = target(entry, r.get("property") or "password")
        edits.append(("data", r["key"], r.get("property"), path, key))
        items.add(entry["op"]); paths.add(path)
    for d in spec.get("dataFrom") or []:
        if "sourceRef" in d or "extract" not in d:
            return text, None, f"ExternalSecret {name}: a dataFrom other than extract"
        entry = item_for(d["extract"]["key"], by_op)
        path = star_path(entry)
        edits.append(("extract", d["extract"]["key"], None, path, None))
        items.add(entry["op"]); paths.add(path)
    if paths & pushed or not all(p.startswith("cluster/") for p in paths):
        return text, None, f"ExternalSecret {name}: reads {sorted(paths)} (a PushSecret target or not cluster/), moves with its PushSecret"

    text = replace_once(text, rf"^(\s*name:\s*){re.escape(OLD)}\s*$", rf"\g<1>{NEW}", f"{name}: store name")
    for kind, title, prop, path, key in edits:
        t = re.escape(title)
        quoted = rf"(?:{t}|\"{t}\"|'{t}')"
        if kind == "extract":
            text = replace_once(text, rf"^(\s*key:\s*){quoted}[ \t]*$", rf"\g<1>{path}", f"{name}: extract key {title!r}")
        elif prop is not None:
            pat = rf"^(\s*key:\s*){quoted}[ \t]*\n(\s*property:\s*)(?:{re.escape(prop)}|\"{re.escape(prop)}\"|'{re.escape(prop)}')[ \t]*$"
            text = replace_once(text, pat, lambda m, p=path, k=key: f"{m.group(1)}{p}\n{m.group(2)}{k}", f"{name}: {title!r} {prop!r}")
        else:
            pat = rf"^(\s*)key:\s*{quoted}[ \t]*$(?!\n\s*property:)"
            text = replace_once(text, pat, lambda m, p=path, k=key: f"{m.group(1)}key: {p}\n{m.group(1)}property: {k}", f"{name}: {title!r} without property")
    info = {"externalsecret": name, "secret": (spec.get("target") or {}).get("name") or name,
            "items": sorted(items)}
    return text, info, None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("namespace")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    by_op, pushed = load_mapping()
    moved, left = [], []
    for f in sorted((REPO / "kubernetes/apps" / args.namespace).rglob("*.yaml")):
        text = f.read_text()
        if OLD not in text:
            continue
        rel = str(f.relative_to(REPO))
        parts = SEP.split(text)
        out = []
        for part in parts:
            try:
                doc = yaml.safe_load(part)
            except yaml.YAMLError:
                doc = None
            if OLD not in part:
                out.append(part); continue
            if isinstance(doc, dict) and doc.get("kind") == "HelmRelease":
                entries = ((doc.get("spec") or {}).get("values") or {}).get("externalSecrets") or {}
                new = part
                for es_name, entry in entries.items():
                    if (entry.get("secretStoreRef") or {}).get("name") != OLD:
                        continue
                    hr = f"{doc['metadata']['name']}/{es_name}"
                    new, info, why = move_doc(new, {"metadata": {"name": hr}, "spec": entry}, by_op, pushed)
                    if why:
                        left.append(f"{rel}: HelmRelease {why}")
                    else:
                        info["file"] = rel; info["secret"] = None; moved.append(info)
                if OLD in new and not any(l.startswith(f"{rel}: HelmRelease") for l in left):
                    left.append(f"{rel}: HelmRelease still names {OLD} outside values.externalSecrets")
                out.append(new); continue
            if not isinstance(doc, dict) or doc.get("kind") != "ExternalSecret":
                kind = doc.get("kind") if isinstance(doc, dict) else "?"
                left.append(f"{rel}: {kind} names {OLD}"); out.append(part); continue
            new, info, why = move_doc(part, doc, by_op, pushed)
            if why:
                left.append(f"{rel}: {why}")
            else:
                info["file"] = rel; moved.append(info)
            out.append(new)
        seps = SEP.findall(text)
        joined = out[0] + "".join(s + p for s, p in zip(seps, out[1:]))
        if joined != text and not args.dry_run:
            f.write_text(joined)
    items = sorted({i for m in moved for i in m["items"]})
    print(json.dumps({"namespace": args.namespace, "moved": moved, "items": items, "left": left}, indent=1))


if __name__ == "__main__":
    main()
