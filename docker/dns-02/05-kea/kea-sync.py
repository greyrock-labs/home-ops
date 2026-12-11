#!/usr/bin/env python3
"""Keep Kea's reservations in step with NetBox.

Builds kea-dhcp4.conf from kea-base.json (subnets and HA, no reservations) and
the NetBox IP addresses tagged dhcp-reservation, whose comments carry
"MAC <mac>; DHCP server <dhcp-vlanNN>". Each reservation goes into the subnet
whose user-context names that router DHCP server.

It syncs at startup, every SYNC_INTERVAL seconds, and whenever NetBox's
webhook arrives at POST /hook (signed with WEBHOOK_SECRET). A changed config is
checked with Kea's config-test over its control socket (/run/kea, a volume
shared with Kea) before it is written, then Kea reloads it. At
startup, before Kea runs, the config is only written. GET /healthz answers 200
once a config exists. Kept identical in docker/dns-02 and nix-config's modules/services/kea.
"""
import hashlib
import hmac
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("KEA_BASE", "/script/kea-base.json")
OUT = os.environ.get("KEA_CONFIG", "/config/kea-dhcp4.conf")
KEA_SOCKET = os.environ.get("KEA_SOCKET", "/run/kea/kea4-ctrl-socket")
KEA_INTERFACE = os.environ["KEA_INTERFACE"]
KEA_SERVER_NAME = os.environ["KEA_SERVER_NAME"]
LISTEN = os.environ["LISTEN"]
NETBOX_URL = os.environ.get("NETBOX_URL", "https://netbox.greyrock.io")
# NetBox's copy button includes the header word ("Bearer nbt_..."); accept it either way.
NETBOX_TOKEN = re.sub(r"^(Bearer|Token)\s+", "", os.environ["NETBOX_TOKEN"].strip())
SYNC_INTERVAL = int(os.environ.get("SYNC_INTERVAL", "900"))
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"].encode()

lock = threading.Lock()


def log(msg):
    print(time.strftime("%Y-%m-%dT%H:%M:%S"), msg, flush=True)


def netbox_reservations():
    auth = "Bearer" if NETBOX_TOKEN.startswith("nbt_") else "Token"  # v2 tokens, else legacy v1
    req = urllib.request.Request(
        f"{NETBOX_URL}/api/ipam/ip-addresses/?tag=dhcp-reservation&limit=1000",
        headers={"Authorization": f"{auth} {NETBOX_TOKEN}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.load(r)["results"]
    out = {}
    for r in rows:
        mac = re.search(r"MAC ([0-9A-Fa-f:]{17})", r["comments"])
        server = re.search(r"DHCP server (dhcp-vlan\d+)", r["comments"])
        if not (mac and server):
            raise ValueError(f"cannot parse reservation {r['address']}")
        out.setdefault(server.group(1), []).append({
            "hw-address": mac.group(1).lower(),
            "ip-address": r["address"].split("/")[0],
            "user-context": {"name": r["description"]},
        })
    for res in out.values():
        res.sort(key=lambda h: tuple(int(o) for o in h["ip-address"].split(".")))
    return out


def build():
    with open(BASE) as f:
        cfg = json.load(f)
    d = cfg["Dhcp4"]
    d["interfaces-config"]["interfaces"] = [KEA_INTERFACE]
    for lib in d["hooks-libraries"]:
        for ha in lib.get("parameters", {}).get("high-availability", []):
            ha["this-server-name"] = KEA_SERVER_NAME
    res = netbox_reservations()
    for s in d["subnet4"]:
        s["reservations"] = res.get(s["user-context"]["router-dhcp-server"], [])
    count = sum(len(s["reservations"]) for s in d["subnet4"])
    return cfg, count


def kea(command, arguments=None):
    body = {"command": command}
    if arguments is not None:
        body["arguments"] = arguments
    # Kea's control socket takes one JSON command and answers, then closes.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(30)
        s.connect(KEA_SOCKET)
        s.sendall(json.dumps(body).encode())
        data = b""
        while True:
            try:
                data += s.recv(65536)
                reply = json.loads(data)
                break
            except json.JSONDecodeError:
                continue
    return reply[0] if isinstance(reply, list) else reply


def kea_running():
    try:
        kea("version-get")
        return True
    except OSError:
        return False


def sync(reason):
    with lock:
        try:
            cfg, count = build()
        except Exception as e:  # NetBox unreachable or a bad entry: keep the current config
            log(f"sync ({reason}): NetBox read failed, config unchanged: {e}")
            return False
        text = json.dumps(cfg, indent=2) + "\n"
        try:
            with open(OUT) as f:
                if f.read() == text:
                    return True
        except FileNotFoundError:
            pass
        running = kea_running()
        if running:
            result = kea("config-test", cfg)
            if result.get("result") != 0:
                log(f"sync ({reason}): Kea rejected the new config, not applied: {result.get('text')}")
                return False
        tmp = OUT + ".tmp"
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, OUT)
        if running:
            result = kea("config-reload")
            log(f"sync ({reason}): {count} reservations written; config-reload: {result.get('text')}")
            return result.get("result") == 0
        log(f"sync ({reason}): {count} reservations written (Kea not running yet)")
        return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        ok = self.path == "/healthz" and os.path.exists(OUT)
        self.send_response(200 if ok else 503)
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
    # The first config has to exist before Kea can start; retry until NetBox answers.
    while not sync("startup") and not os.path.exists(OUT):
        time.sleep(15)
    threading.Thread(target=periodic, daemon=True).start()
    host, port = LISTEN.rsplit(":", 1)
    log(f"listening on {LISTEN}")
    ThreadingHTTPServer((host, int(port)), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
