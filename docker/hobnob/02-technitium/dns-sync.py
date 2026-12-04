#!/usr/bin/env python3
"""Keep Technitium's internal.greyrock.io in step with NetBox.

Every NetBox IP address with a dns_name in internal.greyrock.io gets an A (IPv4)
or AAAA (IPv6) record, and a PTR in the most specific reverse zone Technitium
holds for it; an address with no reverse zone gets none (logged). The Technitium
user needs rights on each reverse zone; zones it cannot see are left out. The records this owns
carry the comment "netbox"; a record without it is never changed or deleted
(the hand-made service names on hobnob and gabble). A record that already
matches NetBox but lacks the comment is adopted: only its comment changes.
A name or address held by a hand-made record with different data is logged
and left alone.

Syncs at startup, every SYNC_INTERVAL seconds, and whenever NetBox's webhook
arrives at POST /hook (signed with WEBHOOK_SECRET). NetBox unreachable or
returning no names changes nothing; a run that would delete more than
MAX_DELETES records skips its deletes. DRY_RUN=1 only logs the plan. Writes go
to the cluster primary (this host's Technitium); the secondary follows by
zone transfer.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ZONE = "internal.greyrock.io"
MARK = "netbox"

DRY_RUN = os.environ.get("DRY_RUN", "") not in ("", "0")
LISTEN = os.environ.get("LISTEN", "")
MAX_DELETES = int(os.environ.get("MAX_DELETES", "20"))
NETBOX_URL = os.environ.get("NETBOX_URL", "https://netbox.greyrock.io")
# NetBox's copy button includes the header word ("Bearer nbt_..."); accept it either way.
NETBOX_TOKEN = re.sub(r"^(Bearer|Token)\s+", "", os.environ["NETBOX_TOKEN"].strip())
SYNC_INTERVAL = int(os.environ.get("SYNC_INTERVAL", "900"))
TECHNITIUM_PASSWORD = os.environ["TECHNITIUM_PASSWORD"]
TECHNITIUM_URL = os.environ.get("TECHNITIUM_URL", "http://10.1.20.27:5380")
TECHNITIUM_USER = os.environ.get("TECHNITIUM_USER", "dns-sync")
TTL = int(os.environ.get("TTL", "3600"))
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").encode()

lock = threading.Lock()


def log(msg):
    print(time.strftime("%Y-%m-%dT%H:%M:%S"), msg, flush=True)


def netbox_names():
    """[(fqdn, address)] for every NetBox IP address named in ZONE."""
    auth = "Bearer" if NETBOX_TOKEN.startswith("nbt_") else "Token"  # v2 tokens, else legacy v1
    req = urllib.request.Request(
        f"{NETBOX_URL}/api/ipam/ip-addresses/?dns_name__iew=.{ZONE}&limit=1000",
        headers={"Authorization": f"{auth} {NETBOX_TOKEN}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.load(r)["results"]
    out = []
    for r in rows:
        name = r["dns_name"].strip(".").lower()
        if name.endswith("." + ZONE):
            out.append((name, r["address"].split("/")[0]))
    return out


def desired(names):
    """Wanted records per (zone, type): {name: value}, plus conflicts within NetBox."""
    want, conflicts = {(ZONE, "A"): {}, (ZONE, "AAAA"): {}}, []
    for name, addr in sorted(names):
        rtype = "A" if ipaddress.ip_address(addr).version == 4 else "AAAA"
        have = want[(ZONE, rtype)].setdefault(name, addr)
        if have != addr:
            conflicts.append(f"NetBox names {name} on both {have} and {addr}; using {have}")
    return want, conflicts


def reverse_zone(addr, zones):
    rev = ipaddress.ip_address(addr).reverse_pointer
    fits = [z for z in zones if rev == z or rev.endswith("." + z)]
    return (max(fits, key=len), rev) if fits else (None, rev)


class Technitium:
    def __init__(self):
        self.token = None

    def call(self, path, **params):
        if self.token:
            params["token"] = self.token
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"{TECHNITIUM_URL}/api/{path}", data=data, timeout=30) as r:
            body = json.load(r)
        if body.get("status") != "ok":
            raise RuntimeError(f"{path} {params.get('domain', '')}: {body.get('errorMessage')}")
        return body.get("response", body)  # login answers with the token at the top level

    def __enter__(self):
        self.token = self.call("user/login", user=TECHNITIUM_USER, **{"pass": TECHNITIUM_PASSWORD})["token"]
        return self

    def __exit__(self, *exc):
        try:
            self.call("user/logout")
        except Exception:
            pass

    def reverse_zones(self):
        return [z["name"].lower() for z in self.call("zones/list")["zones"]
                if z["name"].lower().endswith((".in-addr.arpa", ".ip6.arpa"))]

    def records(self, zone, rtype, field):
        """{name: [(value, ttl, comments)]} for one record type in a zone."""
        out = {}
        for r in self.call("zones/records/get", domain=zone, zone=zone, listZone="true")["records"]:
            if r["type"] == rtype:
                out.setdefault(r["name"].lower(), []).append(
                    (r["rData"][field].strip(".").lower(), r["ttl"], r.get("comments") or ""))
        return out


def plan(want, have):
    """Steps that make `have` match `want` for the records this owns.

    want: {name: value}; have: {name: [(value, ttl, comments)]}.
    Returns (steps, conflicts); a step is (action, name, old, new, ttl).
    """
    steps, conflicts = [], []
    for name, value in sorted(want.items()):
        recs = have.get(name, [])
        owned = [r for r in recs if r[2] == MARK]
        match = [r for r in recs if r[0] == value]
        if match:
            if match[0][2] != MARK:
                steps.append(("adopt", name, value, value, match[0][1]))
            steps += [("delete", name, r[0], None, r[1]) for r in owned if r[0] != value]
            conflicts += [f"{name} also has hand-made {r[0]}" for r in recs if r[2] != MARK and r[0] != value]
        elif owned:
            steps.append(("change", name, owned[0][0], value, owned[0][1]))
            steps += [("delete", name, r[0], None, r[1]) for r in owned[1:]]
        elif recs:
            conflicts.append(f"{name} is hand-made as {recs[0][0]}, NetBox says {value}; left alone")
        else:
            steps.append(("add", name, None, value, TTL))
    for name, recs in sorted(have.items()):
        if name not in want:
            steps += [("delete", name, r[0], None, r[1]) for r in recs if r[2] == MARK]
    return steps, conflicts


def apply(t, zone, rtype, field, steps):
    new_field = "new" + field[0].upper() + field[1:]
    for action, name, old, new, ttl in steps:
        if action == "add":
            t.call("zones/records/add", zone=zone, domain=name, type=rtype, ttl=ttl, comments=MARK, **{field: new})
        elif action in ("adopt", "change"):
            t.call("zones/records/update", zone=zone, domain=name, type=rtype, ttl=ttl, comments=MARK,
                   **{field: old, new_field: new})
        elif action == "delete":
            t.call("zones/records/delete", zone=zone, domain=name, type=rtype, **{field: old})


def sync(reason):
    with lock:
        try:
            names = netbox_names()
        except Exception as e:
            log(f"sync ({reason}): NetBox read failed, nothing changed: {e}")
            return False
        if not names:
            log(f"sync ({reason}): NetBox returned no names, nothing changed")
            return False
        want, conflicts = desired(names)
        try:
            with Technitium() as t:
                rzones = t.reverse_zones()
                for zone in rzones:
                    want[(zone, "PTR")] = {}
                for (zone, rtype), recs in list(want.items()):
                    if rtype == "PTR":
                        continue
                    for name, addr in recs.items():
                        rzone, rev = reverse_zone(addr, rzones)
                        if rzone:
                            want[(rzone, "PTR")][rev] = name
                        else:
                            conflicts.append(f"no reverse zone for {addr} ({name}); no PTR")
                # Forward zones first: deleting an A record also deletes the PTR
                # pointing at it, so the reverse zones are read after that.
                field = {"A": "ipAddress", "AAAA": "ipAddress", "PTR": "ptrName"}
                changes = {}
                for phase in (("A", "AAAA"), ("PTR",)):
                    plans = {}
                    for (zone, rtype), recs in want.items():
                        if rtype in phase:
                            steps, conf = plan(recs, t.records(zone, rtype, field[rtype]))
                            plans[(zone, rtype)] = steps
                            conflicts += conf
                    deletes = sum(1 for steps in plans.values() for s in steps if s[0] == "delete")
                    if deletes > MAX_DELETES:
                        log(f"sync ({reason}): {deletes} {'/'.join(phase)} deletes exceed MAX_DELETES={MAX_DELETES}; skipping deletes")
                        plans = {k: [s for s in v if s[0] != "delete"] for k, v in plans.items()}
                    for (zone, rtype), steps in plans.items():
                        for action, name, old, new, _ in steps:
                            log(f"sync ({reason}): {'would ' if DRY_RUN else ''}{action} {rtype} {name} {old or ''} -> {new or ''}")
                        if steps:
                            changes[rtype] = changes.get(rtype, 0) + len(steps)
                        if not DRY_RUN:
                            apply(t, zone, rtype, field[rtype], steps)
                for c in conflicts:
                    log(f"sync ({reason}): conflict: {c}")
                if changes:
                    log(f"sync ({reason}): {len(names)} names; changes {changes}{' (dry run)' if DRY_RUN else ''}")
        except Exception as e:
            log(f"sync ({reason}): Technitium update failed: {e}")
            return False
        return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200 if self.path == "/healthz" else 404)
        self.end_headers()

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        want = hmac.new(WEBHOOK_SECRET, body, hashlib.sha512).hexdigest()
        if self.path != "/hook" or not hmac.compare_digest(want, self.headers.get("X-Hook-Signature", "")):
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(202)
        self.end_headers()
        threading.Thread(target=sync, args=("webhook",), daemon=True).start()


def periodic():
    while True:
        time.sleep(SYNC_INTERVAL)
        sync("timer")


def main():
    sync("startup")
    if not LISTEN:  # one-shot run, e.g. a dry run by hand
        return 0
    threading.Thread(target=periodic, daemon=True).start()
    host, port = LISTEN.rsplit(":", 1)
    log(f"listening on {LISTEN}")
    ThreadingHTTPServer((host, int(port)), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
