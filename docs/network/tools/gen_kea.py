#!/usr/bin/env python3
"""Generate kea-dhcp4.conf for hobnob and gabble from NetBox.

usage: NETBOX_TOKEN=... gen_kea.py <repo root>

Writes docker/<host>/05-kea/kea-dhcp4.conf for both hosts. The subnets copy the
router's DHCP settings; reservations are the NetBox IP addresses tagged
dhcp-reservation, whose comments carry "MAC <mac>; DHCP server <dhcp-vlanNN>".
Both files are the same apart from the listening address and HA server name.
No secrets are emitted.
"""
import json
import os
import re
import sys
import urllib.request

NETBOX = os.environ.get("NETBOX_URL", "https://netbox.greyrock.io")
DNS = "10.1.20.23, 10.1.20.25"
NTP = "10.1.20.16, 10.1.20.17, 10.1.20.18, 10.1.20.19"
DOMAIN = "internal.greyrock.io"
HOSTS = {"hobnob": "10.1.20.29", "gabble": "10.1.20.30"}
HA_PORT = 8005

# One entry per router DHCP server. "serve": False keeps a subnet out of the
# config. Relayed subnets match their relay's giaddr; VLAN 20 is the NUCs' own
# network, so Kea hears its broadcasts directly.
SUBNETS = [
    {"id": 10, "server": "dhcp-vlan10", "subnet": "10.1.10.0/24", "pool": "10.1.10.6 - 10.1.10.254",
     "router": "10.1.10.1", "dns": DNS, "ntp": NTP, "domain": DOMAIN, "netboot": True, "lease": 28800, "serve": True},
    {"id": 20, "server": "dhcp-vlan20", "subnet": "10.1.20.0/24", "pool": "10.1.20.6 - 10.1.20.254",
     "router": "10.1.20.1", "dns": DNS, "ntp": NTP, "domain": None, "netboot": True, "lease": 28800, "serve": True},
    {"id": 50, "server": "dhcp-vlan50", "subnet": "10.1.50.0/24", "pool": "10.1.50.6 - 10.1.50.254",
     "router": "10.1.50.1", "dns": DNS, "ntp": NTP, "domain": DOMAIN, "netboot": False, "lease": 28800, "serve": True},
    {"id": 60, "server": "dhcp-vlan60", "subnet": "10.1.60.0/24", "pool": "10.1.60.6 - 10.1.60.254",
     "router": "10.1.60.1", "dns": DNS, "ntp": NTP, "domain": DOMAIN, "netboot": False, "lease": 28800, "serve": True},
    {"id": 99, "server": "dhcp-vlan99", "subnet": "10.1.99.0/24", "pool": "10.1.99.100 - 10.1.99.254",
     "router": "10.1.99.1", "dns": DNS, "ntp": NTP, "domain": DOMAIN, "netboot": False, "lease": 28800, "serve": True},
    {"id": 4000, "server": "dhcp-vlan4000", "subnet": "192.168.23.0/24", "pool": "192.168.23.2 - 192.168.23.254",
     "router": "192.168.23.1", "dns": DNS, "ntp": None, "domain": None, "netboot": False, "lease": 14400, "serve": True},
    {"id": 4001, "server": "dhcp-vlan4001", "subnet": "192.168.24.0/24", "pool": "192.168.24.2 - 192.168.24.254",
     "router": "192.168.24.1", "dns": "1.1.1.1, 8.8.8.8", "ntp": None, "domain": None, "netboot": False, "lease": 28800, "serve": True},
]


def reservations():
    req = urllib.request.Request(
        f"{NETBOX}/api/ipam/ip-addresses/?tag=dhcp-reservation&limit=1000",
        headers={"Authorization": f"Token {os.environ['NETBOX_TOKEN']}", "Accept": "application/json"},
    )
    rows = json.load(urllib.request.urlopen(req))["results"]
    out = {}
    for r in rows:
        mac = re.search(r"MAC ([0-9A-Fa-f:]{17})", r["comments"])
        server = re.search(r"DHCP server (dhcp-vlan\d+)", r["comments"])
        if not (mac and server):
            sys.exit(f"cannot parse reservation {r['address']}: {r['comments']!r}")
        out.setdefault(server.group(1), []).append({
            "hw-address": mac.group(1).lower(),
            "ip-address": r["address"].split("/")[0],
            "user-context": {"name": r["description"]},
        })
    for res in out.values():
        res.sort(key=lambda h: tuple(int(o) for o in h["ip-address"].split(".")))
    return out


def subnet(s, res):
    options = [{"name": "routers", "data": s["router"]}, {"name": "domain-name-servers", "data": s["dns"]}]
    if s["ntp"]:
        options.append({"name": "ntp-servers", "data": s["ntp"]})
    if s["domain"]:
        options.append({"name": "domain-name", "data": s["domain"]})
    sub = {
        "id": s["id"],
        "subnet": s["subnet"],
        "user-context": {"router-dhcp-server": s["server"]},
        "valid-lifetime": s["lease"],
        "pools": [{"pool": s["pool"]}],
        "option-data": options,
        "reservations": res.get(s["server"], []),
    }
    if s["netboot"]:
        sub["next-server"] = "10.255.0.1"
        sub["boot-file-name"] = "netboot.xyz-snponly.efi"
    return sub


def config(host, res):
    peers = [
        {"name": "hobnob", "url": f"http://{HOSTS['hobnob']}:{HA_PORT}/", "role": "primary", "auto-failover": True},
        {"name": "gabble", "url": f"http://{HOSTS['gabble']}:{HA_PORT}/", "role": "standby", "auto-failover": True},
    ]
    # Kea is the only DHCP server on every subnet, so it answers a request for a
    # lease it does not know (another server's) instead of staying silent.
    return {"Dhcp4": {
        "authoritative": True,
        "interfaces-config": {"interfaces": [f"enp0s25/{HOSTS[host]}"]},
        "lease-database": {"type": "memfile", "persist": True, "lfc-interval": 3600},
        "hooks-libraries": [
            {"library": "libdhcp_lease_cmds.so", "parameters": {}},
            {"library": "libdhcp_ha.so", "parameters": {"high-availability": [{
                "this-server-name": host,
                "mode": "hot-standby",
                "heartbeat-delay": 10000,
                "max-response-delay": 60000,
                "max-ack-delay": 5000,
                "max-unacked-clients": 5,
                "peers": peers,
            }]}},
        ],
        "subnet4": [subnet(s, res) for s in SUBNETS if s["serve"]],
        "loggers": [{"name": "kea-dhcp4", "output-options": [{"output": "stdout"}], "severity": "INFO"}],
    }}


def main():
    root = sys.argv[1]
    res = reservations()
    for host in HOSTS:
        path = os.path.join(root, "docker", host, "05-kea", "kea-dhcp4.conf")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("// Generated by docs/network/tools/gen_kea.py from NetBox; do not edit by hand.\n")
            json.dump(config(host, res), f, indent=2)
            f.write("\n")
    served = [s["server"] for s in SUBNETS if s["serve"]]
    print(f"{len(served)} subnets ({', '.join(served)}), "
          f"{sum(len(res.get(s, [])) for s in served)} reservations served of {sum(map(len, res.values()))}")


main()
