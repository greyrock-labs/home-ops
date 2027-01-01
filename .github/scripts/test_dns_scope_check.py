#!/usr/bin/env python3
"""Tests of dns_scope_check.py. Offline, standard library only."""
import contextlib, io, json, pathlib, sys, unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import dns_scope_check as checker

CI = pathlib.Path(__file__).parents[1] / "workflows" / "ci.yaml"


def obj(kind, spec=None, scope=None, annotations=None, name="app"):
    labels = {"dns-scope": scope} if scope else {}
    return {"kind": kind, "metadata": {"name": name, "namespace": "ns", "labels": labels, "annotations": annotations or {}}, "spec": spec or {}}


def proxy(scope, name="proxy"):
    return obj("EnvoyProxy", {"provider": {"kubernetes": {"envoyService": {"labels": {"dns-scope": scope} if scope else {}}}}}, name=name)


def gateway(**infrastructure):
    annotations = {"external-dns.kubernetes.io/hostname": "ingress.example"}
    spec = {"gatewayClassName": "envoy", "infrastructure": {"annotations": annotations, **infrastructure}, "listeners": [{"name": "http"}]}
    return obj("Gateway", spec, name="gw")


CLASS = obj("GatewayClass", {"parametersRef": {"kind": "EnvoyProxy", "name": "proxy", "namespace": "ns"}}, name="envoy")
LISTENERS = obj("ListenerSet", {"listeners": [{"name": "https", "hostname": "*.example"}, {"name": "plain"}]}, name="set")


class DnsScope(unittest.TestCase):
    def problems(self, *items):
        return checker.check({"any": list(items)})[1]

    def assertFails(self, where, *items):
        problems = self.problems(*items)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(where, problems[0])

    def test_route(self):
        spec = {"hostnames": ["a.example"]}
        for scope in checker.SCOPES:
            self.assertEqual(self.problems(obj("HTTPRoute", spec, scope)), [])
        self.assertFails("HTTPRoute ns/app: a.example: dns-scope is missing", obj("HTTPRoute", spec))
        self.assertFails("dns-scope is public", obj("HTTPRoute", spec, "public"))

    def test_annotation(self):
        for prefix in ("external-dns.kubernetes.io", "external-dns.alpha.kubernetes.io"):
            for key in (f"{prefix}/hostname", f"{prefix}/internal-hostname"):
                for kind in ("HTTPRoute", "Service"):
                    self.assertFails("a.example, b.example", obj(kind, annotations={key: "a.example, b.example"}))
                    self.assertEqual(self.problems(obj(kind, scope="internal", annotations={key: "a.example"})), [])
        self.assertEqual(self.problems(obj("Service", annotations={"external-dns.kubernetes.io/target": "a.example"})), [])

    def test_service_cannot_be_public_only(self):
        self.assertFails("dns-scope is external", obj("Service", scope="external", annotations={"external-dns.kubernetes.io/hostname": "a.example"}))

    def test_other_controller_is_no_exemption(self):
        annotations = {"external-dns.kubernetes.io/controller": "none"}
        self.assertFails("a.example", obj("DNSEndpoint", {"endpoints": [{"dnsName": "a.example"}]}, annotations=annotations))

    def test_name_from_listener(self):
        def route(**ref):
            return obj("HTTPRoute", {"parentRefs": [{"kind": "ListenerSet", "name": "set", **ref}]})

        self.assertFails("*.example", LISTENERS, route())
        self.assertFails("*.example", LISTENERS, route(namespace="ns", sectionName="https"))
        self.assertEqual(self.problems(LISTENERS, route(sectionName="plain")), [])
        self.assertEqual(self.problems(LISTENERS, route(namespace="other")), [])

    def test_route_without_a_name(self):
        redirect = obj("HTTPRoute", {"parentRefs": [{"name": "gw", "sectionName": "http"}]})
        self.assertEqual(self.problems(CLASS, gateway(), proxy("internal"), redirect), [])

    def test_gateway_service(self):
        for scope in ("internal", "shared"):
            self.assertEqual(self.problems(CLASS, gateway(), proxy(scope)), [])
        for scope in (None, "external", "intrenal"):
            self.assertFails("ingress.example", CLASS, gateway(), proxy(scope))
        self.assertFails("ingress.example", CLASS, gateway())

    def test_gateway_uses_its_own_proxy(self):
        own = gateway(parametersRef={"kind": "EnvoyProxy", "name": "own"})
        self.assertFails("ingress.example", CLASS, own, proxy("internal"), proxy(None, "own"))
        self.assertEqual(self.problems(CLASS, own, proxy(None), proxy("internal", "own")), [])
        no_class_proxy = obj("GatewayClass", name="envoy")
        self.assertFails("ingress.example", no_class_proxy, gateway(), proxy("internal", "own"))

    def test_dnsendpoint(self):
        spec = {"endpoints": [{"dnsName": "a.example"}]}
        self.assertFails("DNSEndpoint ns/app", obj("DNSEndpoint", spec))
        self.assertEqual(self.problems(obj("DNSEndpoint", spec, "shared")), [])

    def test_operators_read_the_routes_labels(self):
        def grafana(labels):
            return obj("Grafana", {"httpRoute": {"metadata": {"labels": labels}, "spec": {"hostnames": ["a.example"]}}}, "internal")

        def pocket_id(labels):
            return obj("PocketIDInstance", {"appUrl": "https://a.example", "route": {"enabled": True, "labels": labels}}, "internal")

        for make in (grafana, pocket_id):
            self.assertFails("a.example", make({}))
            self.assertEqual(self.problems(make({"dns-scope": "shared"})), [])

    def test_exit_status(self):
        good, bad = (obj("HTTPRoute", {"hostnames": ["a.example"]}, scope) for scope in ("shared", None))
        for rendered, status in (([good], 0), ([good, bad], 1), ([], 1)):
            with mock.patch("sys.stdin", io.StringIO(json.dumps(rendered))), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(checker.main(), status)

    def test_ci_renders_every_kind(self):
        self.assertIn("--only-kinds " + ",".join(checker.KINDS), CI.read_text())


if __name__ == "__main__":
    unittest.main()
