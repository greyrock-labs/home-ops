#!/usr/bin/env python3
"""Fail when a route would take over a CNAME that nix-config publishes in the internal zone.

Technitium's external-dns reads both the routes here and nix-config's DNSEndpoint. A route's record is a CNAME, so an A
or AAAA of nix-config wins by itself. Between two CNAMEs external-dns picks by target name, so the route needs the label
dns-scope: external, which keeps it out of the internal zone (docs/platform.md, "Gateways and routes").

Needs PyYAML; BaseLoader keeps every value a string. --records reads nix-config's manifest from a file instead of its GitHub mirror.
"""
import argparse, pathlib, sys, urllib.parse, urllib.request

import yaml

RECORDS_URL = "https://raw.githubusercontent.com/greyrock-labs/nix-config/main/kubernetes/dns/dnsendpoint.yaml"


def normalize(name):
    return str(name).rstrip(".").lower()


def cnames(text):
    names = set()
    endpoints = 0
    for doc in yaml.load_all(text, Loader=yaml.BaseLoader):
        if not doc or doc.get("kind") != "DNSEndpoint":
            continue
        for endpoint in doc["spec"]["endpoints"]:
            endpoints += 1
            if endpoint["recordType"] == "CNAME":
                names.add(normalize(endpoint["dnsName"]))
    if not endpoints:
        sys.exit("nix-config's manifest has no DNS records; the check cannot tell anything")
    return names


def routes(node, labels=None):
    """Yield (hostname, labels) for every mapping with hostnames, in a route or in Helm values."""
    if isinstance(node, list):
        for item in node:
            yield from routes(item, labels)
    elif isinstance(node, dict):
        metadata = node.get("metadata")
        # A HelmRelease's own labels do not reach the route its chart renders.
        if "kind" in node and isinstance(metadata, dict):
            labels = metadata.get("labels") if node["kind"] != "HelmRelease" else None
        # Pocket ID's operator takes the route's hostname from appUrl.
        if node.get("kind") == "PocketIDInstance" and "spec" in node:
            route = node["spec"].get("route") or {}
            if not route.get("hostnames"):
                yield normalize(urllib.parse.urlsplit(node["spec"]["appUrl"]).hostname), route.get("labels") or {}
        hostnames = node.get("hostnames")
        if isinstance(hostnames, list):
            for hostname in hostnames:
                yield normalize(hostname), node.get("labels") or labels or {}
        for value in node.values():
            yield from routes(value, labels)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--records", type=pathlib.Path)
    parser.add_argument("--path", type=pathlib.Path, default=pathlib.Path("kubernetes"))
    args = parser.parse_args()

    if args.records:
        text = args.records.read_text()
    else:
        with urllib.request.urlopen(RECORDS_URL, timeout=30) as response:
            text = response.read().decode()
    aliases = cnames(text)

    seen = 0
    conflicts = []
    for path in sorted(args.path.rglob("*.yaml")):
        for doc in yaml.load_all(path.read_text(), Loader=yaml.BaseLoader):
            for hostname, labels in routes(doc):
                seen += 1
                if hostname in aliases and labels.get("dns-scope") != "external":
                    conflicts.append((path, hostname))
    if not seen:
        sys.exit(f"no route hostnames found under {args.path}")
    for path, hostname in conflicts:
        print(f"{path}: {hostname} is a CNAME in nix-config; label the route dns-scope: external to keep that record")
    if conflicts:
        return 1
    print(f"dns conflict check: ok ({seen} route hostnames, {len(aliases)} CNAMEs in nix-config)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
