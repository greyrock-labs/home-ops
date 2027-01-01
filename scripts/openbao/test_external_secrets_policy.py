#!/usr/bin/env python3
"""Test what external-secrets.hcl grants: kv/cluster/, kv/cluster-push/ and the DNS nodes' greyrock.io keys, no more."""
import re
import unittest
from pathlib import Path

POLICY = Path(__file__).resolve().parent / "policies/external-secrets.hcl"
BLOCK = re.compile(r'path "([^"]+)" \{\n  capabilities = \[([^\]]*)\]\n\}')
PUSH = ["create", "read", "update"]


class ExternalSecretsPolicy(unittest.TestCase):
    def test_grants(self):
        text = "\n".join(line for line in POLICY.read_text().splitlines() if not line.startswith("#"))
        grants = {path: re.findall(r'"([^"]+)"', caps) for path, caps in BLOCK.findall(text)}
        # A block the pattern does not read would be a grant this test does not see.
        self.assertEqual(BLOCK.sub("", text).strip(), "")
        self.assertEqual(grants, {
            "kv/data/cluster/*": ["read"],
            "kv/data/cluster-push/*": PUSH,
            "kv/metadata/cluster-push/*": PUSH,
            "kv/data/hosts/dns-01/bind-cluster-tsig": ["read"],
            "kv/data/hosts/dns-02/bind-cluster-tsig": ["read"],
            "kv/data/hosts/dns-03/bind-cluster-tsig": ["read"],
        })


if __name__ == "__main__":
    unittest.main()
