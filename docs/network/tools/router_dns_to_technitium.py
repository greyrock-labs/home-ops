#!/usr/bin/env python3
"""Copy the router's hand-made internal.greyrock.io DNS entries into Technitium.

usage: router_dns_to_technitium.py <terse-export.txt> [--apply]

The export is `/ip dns static print terse without-paging` from office-gw. Only
A records under internal.greyrock.io with a hand-made comment (static-lease,
infra, service) are copied; external-dns and dexd rebuild their own records.

Runs against the cluster primary (TECHNITIUM_URL, default
https://technitium-hobnob.internal.greyrock.io) as admin, with the password in
TECHNITIUM_PASSWORD. The forward zone and the reverse zones for 10.1.0.0/16 and
10.255.255.0/24 are created as members of the cluster catalog so the secondary
picks them up. Each address gets one PTR, preferring the
`static-lease name` entry, then `infra`, then `static-lease hostname`; `service`
entries point at another host's address and never get one. Without --apply it
only prints what it would do.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ZONE = "internal.greyrock.io"
REVERSE = (("10.1.0.0/16", "1.10.in-addr.arpa"), ("10.255.255.0/24", "255.255.10.in-addr.arpa"))
CATALOG = "cluster-catalog.dns.internal.greyrock.io"
COMMENTS = ("static-lease name", "static-lease hostname", "static-lease", "infra", "service")
PTR_ORDER = ("static-lease name", "infra", "static-lease hostname", "static-lease")

export, apply = sys.argv[1], "--apply" in sys.argv[2:]
url = os.environ.get("TECHNITIUM_URL", "https://technitium-hobnob.internal.greyrock.io")


def parse(line):
    # The comment is unquoted in terse output even when it contains a space.
    m = re.search(r"comment=(.*?) (?=name=|regexp=)", line)
    fields = dict(re.findall(r'([\w-]+)=("[^"]*"|\S+)', line))
    rec = {k: v.strip('"') for k, v in fields.items()}
    rec["comment"] = m.group(1).strip('"') if m else None
    return rec


records = []
for line in open(export):
    if not re.match(r"\s*\d+", line):
        continue
    r = parse(line)
    if r.get("type", "A") == "A" and r.get("name", "").endswith("." + ZONE) and r["comment"] in COMMENTS:
        records.append(r)

# Keep only the friendly name: drop a device-reported hostname when the same
# address also has a `static-lease name` entry.
named = {r["address"] for r in records if r["comment"] == "static-lease name"}
records = [r for r in records if not (r["comment"] == "static-lease hostname" and r["address"] in named)]

ptr_for = {}
for r in sorted(records, key=lambda r: PTR_ORDER.index(r["comment"]) if r["comment"] in PTR_ORDER else 99):
    if r["comment"] != "service":
        ptr_for.setdefault(r["address"], r["name"])

print(f"{len(records)} records, {len(ptr_for)} with PTR")
for r in records:
    ptr = "ptr" if ptr_for.get(r["address"]) == r["name"] else ""
    print(f"  {r['name']:55} {r['address']:15} {r['comment']:22} {ptr}")
if not apply:
    sys.exit(0)


def call(path, **params):
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"{url}/api/{path}", data=data, headers=headers)
    body = json.load(urllib.request.urlopen(req))
    if body.get("status") != "ok":
        raise SystemExit(f"{path} {params.get('domain') or params.get('zone')}: {body.get('errorMessage')}")
    return body.get("response", {})


headers = {}
login = urllib.request.urlopen(
    urllib.request.Request(
        f"{url}/api/user/login",
        data=urllib.parse.urlencode({"user": "admin", "pass": os.environ["TECHNITIUM_PASSWORD"]}).encode(),
    )
)
headers["Authorization"] = "Bearer " + json.load(login)["token"]

existing = {z["name"] for z in call("zones/list")["zones"]}
for zone, name in ((ZONE, ZONE),) + REVERSE:
    if name in existing:
        print(f"zone {name} exists")
    else:
        call("zones/create", zone=zone, type="Primary", catalog=CATALOG)
        print(f"created zone {name}")

for r in records:
    call(
        "zones/records/add",
        domain=r["name"],
        zone=ZONE,
        type="A",
        ipAddress=r["address"],
        ttl=86400,
        overwrite="true",
        ptr="true" if ptr_for.get(r["address"]) == r["name"] else "false",
        comments=r["comment"],
    )
print(f"added {len(records)} records")
