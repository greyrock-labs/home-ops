#!/usr/bin/env python3
"""Fail when a route shares a name with nix-config's DNS records and is not labelled dns-scope: external.

Technitium's external-dns reads both the routes here and nix-config's DNSEndpoint. The label keeps the route out of the
internal zone, so nix-config's record stands (docs/platform.md, "Gateways and routes"). Without it external-dns warns about
the conflict on every pass when nix-config has an A or AAAA, and may take the route's record when it has a CNAME. In the
cluster's BIND, routes and DNSEndpoints have an external-dns each, and whichever writes a shared name first keeps it.

Needs PyYAML; BaseLoader keeps every value a string. --records reads nix-config's manifest from a file instead of GitHub.
"""
import argparse, pathlib, sys, urllib.parse, urllib.request

import yaml

RECORDS_URL = "https://raw.githubusercontent.com/greyrock-labs/nix-config/main/kubernetes/dns/dnsendpoint.yaml"
DOCS_URL = "https://github.com/greyrock-labs/home-ops/blob/main/docs/platform.md#gateways-and-routes"
HELP = f"""
To fix it, label each route above dns-scope: external, so that nix-config's record stands at home:
  - an HTTPRoute: metadata.labels
  - app-template: route.<name>.labels in the HelmRelease's values
If home should use the route instead, remove the name from nix-config.
Docs: {DOCS_URL}"""


def normalize(name):
    return str(name).rstrip(".").lower()


def records(text):
    names = set()
    for doc in yaml.load_all(text, Loader=yaml.BaseLoader):
        if not doc or doc.get("kind") != "DNSEndpoint":
            continue
        for endpoint in doc["spec"]["endpoints"]:
            names.add(normalize(endpoint["dnsName"]))
    if not names:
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
    published = records(text)

    seen = 0
    conflicts = []
    for path in sorted(args.path.rglob("*.yaml")):
        for doc in yaml.load_all(path.read_text(), Loader=yaml.BaseLoader):
            for hostname, labels in routes(doc):
                seen += 1
                if hostname in published and labels.get("dns-scope") != "external":
                    conflicts.append((path, hostname))
    if not seen:
        sys.exit(f"no route hostnames found under {args.path}")
    for path, hostname in conflicts:
        print(f"{path}: {hostname} is also a DNS record of nix-config")
    if conflicts:
        print(HELP)
        return 1
    print(f"dns conflict check: ok ({seen} route hostnames, {len(published)} names in nix-config)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
