#!/usr/bin/env python3
"""Fail when a DNS name in the rendered cluster has no dns-scope label, or one external-dns does not know.

Without the label no external-dns instance publishes the name (docs/platform.md, "Gateways and routes"). It reads the output of
`flate build all -o json --only-kinds <KINDS>`, not the files, because a chart may ignore labels set in its values. What an
operator makes in the cluster is not in there, so its source is read instead: Grafana's and Pocket ID's own objects for their
routes, and the Gateways with their EnvoyProxy for the gateways' Services. Where external-dns would skip a name (another
controller, a hostname source), the label is still required: an exemption here could hide a name that loses its record.
"""
import json, re, sys

# The kinds ci.yaml renders; test_dns_scope_check.py compares the two lists.
KINDS = ("HTTPRoute", "DNSEndpoint", "Service", "GatewayClass", "Gateway", "ListenerSet", "EnvoyProxy", "Grafana", "PocketIDInstance")
SCOPES = ("internal", "external", "shared")
# No instance that writes public DNS reads Services.
SERVICE_SCOPES = ("internal", "shared")
HOSTNAME = re.compile(r"external-dns\..*/(internal-)?hostname")
DOCS_URL = "https://github.com/greyrock-labs/home-ops/blob/main/docs/platform.md#gateways-and-routes"


def objects(node):
    if isinstance(node, list):
        for item in node:
            yield from objects(item)
    elif isinstance(node, dict):
        if "kind" in node and "metadata" in node:
            yield node
        else:
            for value in node.values():
                yield from objects(value)


def annotated(annotations):
    values = [value or "" for key, value in (annotations or {}).items() if HOSTNAME.fullmatch(key)]
    return [name.strip() for value in values for name in value.split(",") if name.strip()]


def listener_names(route, by_id):
    """The hostnames of the listeners a route attaches to: external-dns uses them when the route has none itself."""
    names = []
    for ref in route["spec"].get("parentRefs") or []:
        namespace = ref.get("namespace") or route["metadata"].get("namespace")
        parent = by_id.get((ref.get("kind") or "Gateway", namespace, ref["name"]))
        for listener in ((parent or {}).get("spec") or {}).get("listeners") or []:
            if listener.get("hostname") and ref.get("sectionName") in (None, listener["name"]):
                names.append(listener["hostname"])
    return sorted(set(names))


def service_labels(gateway, by_id):
    """The labels of the Service Envoy Gateway makes: from the EnvoyProxy the Gateway names, or else its GatewayClass's."""
    spec, namespace = gateway["spec"], gateway["metadata"].get("namespace")
    ref = (spec.get("infrastructure") or {}).get("parametersRef")
    if not ref:
        # A GatewayClass has no namespace, but the render may give it one.
        classes = [obj for (kind, _, name), obj in by_id.items() if (kind, name) == ("GatewayClass", spec.get("gatewayClassName"))]
        ref = (classes[0].get("spec") or {}).get("parametersRef") if classes else None
        namespace = (ref or {}).get("namespace")
    proxy = by_id.get((ref["kind"], namespace, ref["name"])) if ref else None
    provider = (((proxy or {}).get("spec") or {}).get("provider") or {}).get("kubernetes") or {}
    return (provider.get("envoyService") or {}).get("labels") or {}


def published(obj, by_id):
    """Return (names, labels, allowed scopes) of what the object publishes; no names if it publishes nothing."""
    spec, metadata = obj.get("spec") or {}, obj["metadata"]
    labels, annotations = metadata.get("labels") or {}, metadata.get("annotations") or {}
    if obj["kind"] == "HTTPRoute":
        names = (spec.get("hostnames") or []) + annotated(annotations)
        return names or listener_names(obj, by_id), labels, SCOPES
    if obj["kind"] == "DNSEndpoint":
        return [endpoint["dnsName"] for endpoint in spec.get("endpoints") or []], labels, SCOPES
    if obj["kind"] == "Service":
        return annotated(annotations), labels, SERVICE_SCOPES
    if obj["kind"] == "Gateway":
        names = annotated((spec.get("infrastructure") or {}).get("annotations"))
        return names, service_labels(obj, by_id) if names else {}, SERVICE_SCOPES
    if obj["kind"] == "Grafana":
        route = spec.get("httpRoute") or {}
        return (route.get("spec") or {}).get("hostnames") or [], (route.get("metadata") or {}).get("labels") or {}, SCOPES
    if obj["kind"] == "PocketIDInstance":
        route = spec.get("route") or {}
        return [spec.get("appUrl")] if route.get("enabled") else [], route.get("labels") or {}, SCOPES
    return [], {}, SCOPES


def check(rendered):
    """Return (number of names, problems)."""
    everything = list(objects(rendered))
    by_id = {(obj["kind"], obj["metadata"].get("namespace"), obj["metadata"]["name"]): obj for obj in everything}
    seen, problems = 0, []
    for obj in everything:
        names, labels, allowed = published(obj, by_id)
        seen += len(names)
        if names and labels.get("dns-scope") not in allowed:
            metadata = obj["metadata"]
            where = f"{obj['kind']} {metadata.get('namespace', '-')}/{metadata['name']}"
            if obj["kind"] == "Gateway":
                where += " (its Service's label comes from the EnvoyProxy)"
            scope = labels.get("dns-scope") or "missing"
            problems.append(f"{where}: {', '.join(names)}: dns-scope is {scope}, not {' or '.join(allowed)}")
    return seen, sorted(problems)


def main():
    seen, problems = check(json.load(sys.stdin))
    if not seen:
        print("no DNS names in the rendered cluster; the check cannot tell anything")
        return 1
    if problems:
        print("\n".join(problems))
        print(f"\nDocs: {DOCS_URL}")
        return 1
    print(f"dns scope check: ok ({seen} names)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
