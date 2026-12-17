#!/usr/bin/env python3
"""Copy each mapped 1Password item into kv/, by mapping.yaml, without a value touching disk.

For each item: one `op item get <item> --vault <vault> --format json` (a file attachment named
in the mapping costs one more request, `op read`), the item held in memory only, and its fields
written to their kv/ paths over HTTPS. Nothing is printed but paths, field labels, counts and
hash verdicts.

  scripts/openbao/copy_items.py plan                show the paths and keys each item fills; reads nothing
  scripts/openbao/copy_items.py copy [ITEM ...]     copy every item, or only those named
  scripts/openbao/copy_items.py verify [ITEM ...]   compare 1Password with kv/ by SHA-256, write nothing

ITEM is mapping.yaml's `op` value (`Docker/Zot`). `--from ITEM` starts at that item (after the
daily request limit stopped a run). `--op CMD` chooses the 1Password CLI: op (default, the
owner's own, which authorizes once per shell). Agents have no 1Password access (stage 10).

copy writes a path only if it does not exist yet (check-and-set 0), so a value created or
changed in OpenBao since is never overwritten: an existing path is compared by hash and
reported as "same" or "DIFFERS", and the run fails at the end if any differs. A path under
external_secrets_targets that was written, or exists with the same value, gets custom_metadata
managed-by=external-secrets (a differing one is left unmarked), without
which External Secrets refuses to overwrite them (docs/plan.md, "PushSecret targets must be
marked"). Fields of an item that the mapping leaves out are named (labels only), never copied.
An item mapped "*" takes every field, keyed by label, as an ExternalSecret's dataFrom.extract
does; two fields with one label are refused, as External Secrets refuses them.

The OpenBao token is the owner's login (README.md, "Owner logins").
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from baoapi import ApiError, api

HERE = Path(__file__).resolve().parent
MANAGED = {"managed-by": "external-secrets"}


class CopyError(Exception):
    pass


def digest(data: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def load() -> tuple[list[dict], set[str]]:
    m = yaml.safe_load((HERE / "mapping.yaml").read_text())
    return m["items"], set(m.get("external_secrets_targets") or [])


def targets(item: dict) -> dict[str, dict[str, str | None]]:
    """path -> {kv key: 1Password field label}; {"*": None} for every field."""
    out: dict[str, dict] = defaultdict(dict)
    for field, dest in item["fields"].items():
        if field == "*":
            out[dest]["*"] = None
        else:
            path, key = dest.rsplit(":", 1)
            out[path][key] = field
    return out


def op_item(op: str, vault: str, name: str) -> dict:
    r = subprocess.run([op, "item", "get", name, "--vault", vault, "--format", "json"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise CopyError(f"{op} item get {name!r} --vault {vault!r}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def op_file(op: str, vault: str, name: str, file: str) -> str:
    r = subprocess.run([op, "read", f"op://{vault}/{name}/{file}"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise CopyError(f"{op} read op://{vault}/{name}/{file}: {r.stderr.strip()[:300]}")
    return r.stdout


def field_value(op: str, vault: str, name: str, item: dict, label: str) -> str:
    fields = item.get("fields") or []
    for match in (lambda f: f.get("label") == label,
                  lambda f: (f.get("label") or "").lower() == label.lower(),
                  lambda f: f.get("id") == label):
        hits = [f for f in fields if match(f)]
        if len(hits) == 1:
            return hits[0].get("value") or ""
        if len(hits) > 1:
            raise CopyError(f"{vault}/{name}: {len(hits)} fields are labelled {label!r}")
    if any(f.get("name") == label for f in item.get("files") or []):
        return op_file(op, vault, name, label)
    raise CopyError(f"{vault}/{name}: no field or file {label!r}")


def all_fields(vault: str, name: str, item: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in item.get("fields") or []:
        label = f.get("label") or f.get("id")
        if label in out:
            raise CopyError(f"{vault}/{name}: two fields are labelled {label!r}")
        out[label] = f.get("value") or ""
    return out


def values(op: str, entry: dict) -> tuple[dict[str, dict[str, str]], list[str]]:
    vault, name = entry["op"].split("/", 1)
    item = op_item(op, vault, name)
    out, used = {}, set()
    for path, keys in targets(entry).items():
        if "*" in keys:
            out[path] = all_fields(vault, name, item)
            used |= set(out[path])
        else:
            out[path] = {k: field_value(op, vault, name, item, f) for k, f in keys.items()}
            used |= {f.lower() for f in keys.values()}
    left = sorted({f.get("label") or f.get("id") for f in item.get("fields") or []
                   if (f.get("label") or f.get("id")) not in used
                   and (f.get("label") or "").lower() not in used})
    return out, left


def current(path: str) -> dict[str, str] | None:
    r = api("GET", f"kv/data/{path}")
    if r is None or not (r.get("data") or {}).get("data"):
        return None
    return r["data"]["data"]


def select(items: list[dict], names: list[str], start: str | None) -> list[dict]:
    known = {i["op"] for i in items}
    for n in names + ([start] if start else []):
        if n not in known:
            raise CopyError(f"{n!r} is not an item in mapping.yaml")
    if names:
        items = [i for i in items if i["op"] in names]
    if start:
        items = items[[i["op"] for i in items].index(start):]
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["plan", "copy", "verify"])
    ap.add_argument("items", nargs="*")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--op", default=os.environ.get("OP", "op"))
    args = ap.parse_args()

    items, managed = load()
    items = select(items, args.items, args.start)
    if args.mode == "plan":
        for entry in items:
            for path, keys in targets(entry).items():
                mark = " (managed-by=external-secrets)" if path in managed else ""
                print(f"{entry['op']} -> kv/{path}: {', '.join(sorted(keys))}{mark}")
        print(f"{len(items)} items, {sum(len(targets(i)) for i in items)} paths")
        return

    failed = []
    for n, entry in enumerate(items, 1):
        try:
            data, left = values(args.op, entry)
        except CopyError as e:
            print(f"[{n}/{len(items)}] {entry['op']}: FAILED: {e}", flush=True)
            print(f"stopped; resume with --from {json.dumps(entry['op'])}", file=sys.stderr)
            sys.exit(1)
        for path, kv in data.items():
            have = current(path)
            if args.mode == "verify":
                verdict = "missing" if have is None else ("same" if digest(have) == digest(kv) else "DIFFERS")
            elif have is None:
                try:
                    api("POST", f"kv/data/{path}", {"options": {"cas": 0}, "data": kv})
                    verdict = "written"
                except ApiError as e:
                    if "check-and-set" not in e.message:
                        raise
                    # A version exists after all: deleted, or written since the read.
                    verdict = "exists (deleted or just written), DIFFERS? not overwritten"
            else:
                verdict = "exists, same" if digest(have) == digest(kv) else "exists, DIFFERS (not overwritten)"
            # Only a value this run wrote, or one equal to 1Password's, is handed to External
            # Secrets: a differing one stays unmarked, so a PushSecret cannot replace it.
            if path in managed and args.mode == "copy" and verdict in ("written", "exists, same"):
                api("POST", f"kv/metadata/{path}", {"custom_metadata": MANAGED})
            if path in managed and args.mode == "verify":
                meta = ((api("GET", f"kv/metadata/{path}") or {}).get("data") or {}).get("custom_metadata") or {}
                if meta.get("managed-by") != "external-secrets":
                    verdict += ", NOT marked managed-by=external-secrets"
            if "DIFFERS" in verdict or "missing" in verdict or "NOT" in verdict:
                failed.append(f"kv/{path}")
            print(f"[{n}/{len(items)}] {entry['op']} -> kv/{path} ({len(kv)} keys): {verdict}", flush=True)
        if left:
            print(f"    not copied (not referenced): {', '.join(left)}", flush=True)
    if failed:
        sys.exit(f"{len(failed)} path(s) need a look: {', '.join(failed)}")
    print(f"{args.mode}: {len(items)} items done")


if __name__ == "__main__":
    try:
        main()
    except (ApiError, CopyError) as e:
        sys.exit(str(e))
