#!/usr/bin/env python3
"""Make the deSEC tokens that write to a zone, each limited to its own records.

    desec_tokens.py ZONE

Run by the owner. Asks for a deSEC token that can manage tokens, without showing it.
For every token below with rules for ZONE: makes it when deSEC has none with that name,
adds the missing policies, and stores a new token's value with its issuer,
name and user: in 1Password for the cluster (vault Kubernetes) and Home Assistant (Infrastructure), in OpenBao for the hosts. No value is printed. Running it again changes nothing that is already
right. A token that could not be limited or stored is deleted again.

Uses the bao and op CLIs with the logins of whoever runs it.
"""
import argparse
import getpass
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

API = os.environ.get("DESEC_API", "https://desec.io/api/v1")

# What external-dns may write in a zone. The two TXT records are made by hand (SPF, DMARC).
EXTERNAL_DNS = [
    (None, "A", True),
    (None, "AAAA", True),
    (None, "CNAME", True),
    (None, "TXT", True),
    ("", "TXT", False),
    ("_dmarc", "TXT", False),
]


def challenge(*names):
    return [(name, "TXT", True) for name in names]


def caddy(host, subnet=None):
    return {
        "path": f"hosts/{host}/desec-caddy",
        "used_by": f"{host} Caddy ACME DNS challenge",
        "subnets": [subnet] if subnet else None,
        "rules": {"greyrock.io": challenge("_acme-challenge")},
    }


# Name at deSEC: 1Password item (field token; vault Kubernetes if none is named) or OpenBao path (mount kv, key token), user, and (subname, type, may write) per zone.
TOKENS = {
    "cert-manager": {
        "item": "desec-cert-manager",
        "used_by": "cert-manager in the cluster, through cert-manager-webhook-desec",
        "rules": {
            "cadshosting.com": challenge("_acme-challenge"),
            "greyrock.io": challenge("_acme-challenge", "_acme-challenge.internal"),
        },
    },
    "external-dns": {
        "item": "desec-external-dns",
        "used_by": "external-dns in the cluster (externaldns-desec)",
        "rules": {"cadshosting.com": EXTERNAL_DNS, "greyrock.io": EXTERNAL_DNS},
    },
    "caddy - nas": caddy("nas"),
    "caddy - dns-01": caddy("dns-01"),
    "caddy - dns-02": caddy("dns-02"),
    "caddy - resolver-01": caddy("resolver-01", "192.210.150.84/32"),
    "caddy - resolver-02": caddy("resolver-02", "64.188.8.13/32"),
    "home-assistant": {
        "vault": "Infrastructure",
        "item": "home-assistant-desec",
        "used_by": "Home Assistant Let's Encrypt app",
        "rules": {"greyrock.io": challenge("_acme-challenge.internal")},
    },
}


def call(auth, method, path, body=None):
    request = urllib.request.Request(
        f"{API}{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Token {auth}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read()
    except urllib.error.HTTPError as error:
        # The answer to a request names the problem, never the token.
        sys.exit(f"deSEC: {method} {path}: HTTP {error.code} {error.read().decode()[:300]}")
    return json.loads(text) if text else None


def bao(*args, value=None):
    result = subprocess.run(["bao", "kv", *args], input=value, text=True, capture_output=True)
    if result.returncode:
        sys.exit(f"bao kv {args[0]}: {result.stderr.strip()[:300]}")


def op(vault, *args, value=None):
    result = subprocess.run(["op", "item", *args, "--vault", vault, "--format", "json"], input=value, text=True, capture_output=True)
    if result.returncode:
        sys.exit(f"op item {args[0]}: {result.stderr.strip()[:300]}")
    return json.loads(result.stdout)


def store_item(title, value, record, vault="Kubernetes"):
    """Put the value into the item's field token and the record into its notes. Makes the item if there is none."""
    fields = [
        {"label": "token", "type": "CONCEALED", "value": value},
        {"id": "notesPlain", "label": "notesPlain", "type": "STRING", "purpose": "NOTES", "value": record},
    ]
    if not any(item["title"] == title for item in op(vault, "list")):
        op(vault, "create", "-", value=json.dumps({"title": title, "category": "SERVER", "fields": fields}))
        return
    item = op(vault, "get", title)
    item["fields"] = [field for field in item["fields"] if field["label"] not in ("token", "notesPlain")] + fields
    op(vault, "edit", title, "-", value=json.dumps(item))


def limit(auth, token_id, zone, rules):
    """Add the default policy (no writing) and the zone's rules; return how many were new."""
    url = f"/auth/tokens/{token_id}/policies/rrsets/"
    have = {(p["domain"], p["subname"], p["type"]): p["perm_write"] for p in call(auth, "GET", url)}
    added = 0
    for domain, subname, kind, write in [(None, None, None, False)] + [(zone, *rule) for rule in rules]:
        key = (domain, subname, kind)
        if key in have:
            if have[key] != write:
                sys.exit(f"policy {key} says perm_write={have[key]}, expected {write}: correct it at deSEC")
            continue
        call(auth, "POST", url, {"domain": domain, "subname": subname, "type": kind, "perm_write": write})
        added += 1
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("zone", choices=sorted({zone for token in TOKENS.values() for zone in token["rules"]}))
    zone = parser.parse_args().zone
    prompt = "Paste the deSEC token that can manage tokens, then press Enter: "
    # Shows a * per character where Python can (3.14), so a paste is visible.
    auth = getpass.getpass(prompt, **({"echo_char": "*"} if sys.version_info >= (3, 14) else {})).strip()
    if not auth:
        sys.exit("no token given")
    print("Asking deSEC ...", flush=True)
    existing = {}
    for token in call(auth, "GET", "/auth/tokens/"):
        existing.setdefault(token["name"], []).append(token["id"])
    for name, token in TOKENS.items():
        if zone not in token["rules"]:
            continue
        ids = existing.get(name, [])
        if len(ids) > 1:
            sys.exit(f"{name}: deSEC has {len(ids)} tokens with this name")
        if ids:
            print(f"{name}: exists, {limit(auth, ids[0], zone, token['rules'][zone])} policies added")
            continue
        body = {"name": name}
        if token.get("subnets"):
            body["allowed_subnets"] = token["subnets"]
        new = call(auth, "POST", "/auth/tokens/", body)
        try:
            added = limit(auth, new["id"], zone, token["rules"][zone])
            if "item" in token:
                record = f"issuer: deSEC, Token Management\nname: {name}\nused_by: {token['used_by']}"
                store_item(token["item"], new["token"], record, token.get("vault", "Kubernetes"))
            else:
                bao("put", "-mount=kv", token["path"], "token=-", value=new["token"])
        except BaseException:
            call(auth, "DELETE", f"/auth/tokens/{new['id']}/")
            print(f"{name}: failed, token deleted again", file=sys.stderr)
            raise
        if "item" in token:
            print(f"{name}: made with {added} policies, stored at op://{token.get('vault', 'Kubernetes')}/{token['item']}/token")
            continue
        bao(
            "metadata",
            "put",
            "-mount=kv",
            "-custom-metadata=issuer=deSEC, Token Management",
            f"-custom-metadata=name={name}",
            f"-custom-metadata=used_by={token['used_by']}",
            token["path"],
        )
        print(f"{name}: made with {added} policies, stored at kv/{token['path']}#token")


if __name__ == "__main__":
    main()
