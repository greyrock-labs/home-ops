#!/usr/bin/env python3
"""Test which kv/ paths host_policies.py lets a host read."""
import sys
import types
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import yaml  # noqa: F401
except ImportError:  # allowed() does not need it, and CI runs the tests with the standard library only
    sys.modules["yaml"] = types.ModuleType("yaml")

from host_policies import allowed


class Allowed(unittest.TestCase):
    def test_keys_a_host_checks(self):
        for host, path in (
            ("dhcp-01", "hosts/dhcp-02/kea-ddns-tsig"),
            ("dhcp-01", "hosts/dhcp-02/bind-transfer-tsig"),
            ("dhcp-01", "hosts/dns-03/bind-transfer-tsig"),
            ("dhcp-02", "hosts/dns-01/bind-transfer-tsig"),
        ):
            with self.subTest(host=host, path=path):
                self.assertEqual(allowed(host, path, "test"), path)

    def test_own_and_shared_paths(self):
        for path in ("hosts/dns-01/kea-sync", "cluster/gatus"):
            with self.subTest(path=path):
                self.assertEqual(allowed("dns-01", path, "test"), path)

    def test_everything_else_is_refused(self):
        for host, path in (
            ("dhcp-01", "hosts/dhcp-02/kea-sync"),
            ("dhcp-01", "hosts/dhcp-02/kea-ddns-tsig/other"),
            ("dhcp-02", "hosts/dhcp-01/kea-ddns-tsig"),
            ("dhcp-02", "hosts/dhcp-01/bind-transfer-tsig"),
            ("dns-01", "hosts/dns-02/bind-transfer-tsig"),
            ("dhcp-01", "admin/talos"),
        ):
            with self.subTest(host=host, path=path), self.assertRaisesRegex(SystemExit, "may not read"):
                allowed(host, path, "test")


if __name__ == "__main__":
    unittest.main()
