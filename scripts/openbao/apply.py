#!/usr/bin/env python3
"""Apply the committed OpenBao configuration: the kv/ mount, the policies and the roles.

  scripts/openbao/apply.py plan [STEP]   show what each step would change; changes nothing
  scripts/openbao/apply.py kv            kv/ (KV v2) enabled, max_versions=100
  scripts/openbao/apply.py policies      every policies/*.hcl written as the policy of that name
  scripts/openbao/apply.py roles         approle and kubernetes auth enabled; auth/kubernetes/config;
                                         every roles/<method>/<name>.json written as that role

Each step is idempotent and ends by planning itself again, which must show no change. Nothing is
removed: a live policy or role without a file is listed, for the owner to delete by hand.
roles/kubernetes/config.json is written to auth/kubernetes/config with the cluster's CA
certificate added (configmap kube-root-ca.crt, read with kubectl); no reviewer token is stored,
so OpenBao reviews each client's own JWT (docs/plan.md, "Auth and policies").

The token comes from BAO_TOKEN or ~/.vault-token (the owner's login, README.md "Owner logins"),
the address from BAO_ADDR (default https://bao.greyrock.io). Nothing secret is read or printed:
policies and role settings only; a role's role_id is never read.
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from baoapi import ApiError, api

HERE = Path(__file__).resolve().parent
MAX_VERSIONS = 100
AUTH = {"approle": "approle", "kubernetes": "kubernetes"}


def seconds(v: object) -> object:
    """Durations as OpenBao returns them (seconds), so files may say "1h"."""
    if isinstance(v, str) and re.fullmatch(r"(\d+[hms])+|\d+", v):
        units = {"h": 3600, "m": 60, "s": 1}
        return sum(int(n) * units[u or "s"] for n, u in re.findall(r"(\d+)([hms]?)", v))
    return v


# --- kv ---------------------------------------------------------------------------------------

def kv_mount() -> dict | None:
    mounts = api("GET", "sys/mounts") or {}
    return (mounts.get("data") or mounts).get("kv/")


def kv_plan() -> list[str]:
    mount = kv_mount()
    if mount is None:
        return ["kv/: not enabled -> enabled as KV v2", f"kv/config max_versions: (none) -> {MAX_VERSIONS}"]
    data = mount
    if data.get("type") != "kv" or (data.get("options") or {}).get("version") != "2":
        sys.exit(f"kv/ exists as {data.get('type')} {data.get('options')}: not a KV v2 mount, stopping")
    cfg = (api("GET", "kv/config") or {}).get("data", {})
    if cfg.get("max_versions") != MAX_VERSIONS:
        return [f"kv/config max_versions: {cfg.get('max_versions')} -> {MAX_VERSIONS}"]
    return []


def kv_apply() -> None:
    if kv_mount() is None:
        api("POST", "sys/mounts/kv", {
            "type": "kv", "options": {"version": "2"},
            "description": "Every secret, laid out by consumer (docs/plan.md, Layout in OpenBao)."})
    for _ in range(30):  # a new KV v2 mount upgrades itself for a moment
        try:
            api("POST", "kv/config", {"max_versions": MAX_VERSIONS})
            return
        except ApiError as e:
            if "upgrad" not in e.message.lower():
                raise
            time.sleep(1)
    sys.exit("kv/config: the mount did not finish upgrading")


# --- policies ---------------------------------------------------------------------------------

def policy_files() -> dict[str, str]:
    return {p.stem: p.read_text() for p in sorted((HERE / "policies").glob("*.hcl"))}


def policies_plan() -> list[str]:
    out = []
    live = set(((api("LIST", "sys/policies/acl") or {}).get("data") or {}).get("keys", []))
    for name, text in policy_files().items():
        cur = (api("GET", f"sys/policies/acl/{name}") or {}).get("data", {}).get("policy")
        if cur is None:
            out.append(f"policy {name}: (none) -> policies/{name}.hcl")
        elif cur.strip() != text.strip():
            diff = difflib.unified_diff(cur.splitlines(), text.splitlines(),
                                        f"live {name}", f"policies/{name}.hcl", lineterm="")
            out.append(f"policy {name}: changes\n" + "\n".join("    " + l for l in diff))
    for name in sorted(live - set(policy_files()) - {"root", "default"}):
        out.append(f"policy {name}: live, no file (kept)")
    return [l for l in out if not l.endswith("(kept)")] + [l for l in out if l.endswith("(kept)")]


def policies_apply() -> None:
    for name, text in policy_files().items():
        api("POST", f"sys/policies/acl/{name}", {"policy": text})


# --- roles ------------------------------------------------------------------------------------

def k8s_ca() -> str:
    return subprocess.run(
        ["kubectl", "get", "configmap", "-n", "kube-system", "kube-root-ca.crt",
         "-o", "jsonpath={.data.ca\\.crt}"], check=True, capture_output=True, text=True).stdout


def role_files() -> dict[str, dict]:
    out = {}
    for p in sorted((HERE / "roles").glob("*/*.json")):
        method, name = p.parent.name, p.stem
        path = f"auth/{AUTH[method]}/config" if name == "config" else f"auth/{AUTH[method]}/role/{name}"
        out[path] = json.loads(p.read_text())
    return out


def want(path: str, body: dict) -> dict:
    if path.endswith("kubernetes/config"):
        return {**body, "kubernetes_ca_cert": k8s_ca()}
    return body


def differences(path: str, body: dict, live: dict) -> list[str]:
    out = []
    for k, v in sorted(body.items()):
        cur = live.get(k)
        if k == "kubernetes_ca_cert":
            if (cur or "").strip() != v.strip():
                out.append(f"  {k}: {'set' if cur else '(none)'} -> the cluster CA (kube-root-ca.crt)")
            continue
        if isinstance(v, list) and isinstance(cur, str):
            cur = [x for x in cur.split(",") if x]
        if k.endswith("_cidrs"):  # OpenBao keeps a single address without its /32
            v = [x.removesuffix("/32") for x in v]
            cur = [x.removesuffix("/32") for x in cur or []]
        if seconds(v) != (cur if cur is not None else None) and not (cur in (None, [], "") and v in ([], "", 0, "0")):
            out.append(f"  {k}: {json.dumps(cur)} -> {json.dumps(seconds(v))}")
    return out


def roles_plan() -> list[str]:
    out = []
    auths = (api("GET", "sys/auth") or {}).get("data", {})
    for method, mount in AUTH.items():
        if f"{mount}/" not in auths:
            out.append(f"auth {mount}/: not enabled -> enabled ({method})")
    for path, body in role_files().items():
        mount = path.split("/")[1]
        live = None if f"{mount}/" not in auths else (api("GET", path) or {}).get("data")
        if not live:
            keys = ", ".join(f"{k}={json.dumps(seconds(v))}" for k, v in sorted(body.items()))
            out.append(f"{path}: (none) -> {keys}" + (", kubernetes_ca_cert=the cluster CA" if path.endswith("config") else ""))
            continue
        d = differences(path, want(path, body), live)
        if d:
            out.append(f"{path}: changes\n" + "\n".join(d))
    for method, mount in AUTH.items():
        if f"{mount}/" in auths:
            keys = ((api("LIST", f"auth/{mount}/role") or {}).get("data") or {}).get("keys", [])
            for k in sorted(set(keys) - {p.rsplit("/", 1)[1] for p in role_files() if f"/{mount}/role/" in p}):
                out.append(f"auth/{mount}/role/{k}: live, no file (kept)")
    return out


def roles_apply() -> None:
    auths = (api("GET", "sys/auth") or {}).get("data", {})
    for method, mount in AUTH.items():
        if f"{mount}/" not in auths:
            api("POST", f"sys/auth/{mount}", {"type": method})
    for path, body in role_files().items():
        api("POST", path, want(path, body))


STEPS = {"kv": (kv_plan, kv_apply), "policies": (policies_plan, policies_apply),
         "roles": (roles_plan, roles_apply)}


def plan(steps: list[str]) -> bool:
    changed = False
    for s in steps:
        lines = STEPS[s][0]()
        pending = [l for l in lines if not l.endswith("(kept)")]
        changed |= bool(pending)
        print(f"== {s}: " + ("no change" if not pending else f"{len(pending)} change(s)"))
        for l in lines:
            print("  " + l)
    return changed


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] not in ("plan", *STEPS) or (args[0] == "plan" and any(a not in STEPS for a in args[1:])):
        sys.exit(__doc__)
    if args[0] == "plan":
        plan(args[1:] or list(STEPS))
        return
    STEPS[args[0]][1]()
    if plan([args[0]]):
        sys.exit(f"{args[0]}: still differs after applying")
    print(f"{args[0]}: applied")


if __name__ == "__main__":
    try:
        main()
    except ApiError as e:
        sys.exit(str(e))
