#!/usr/bin/env python3
"""Tests desec_tokens.py without deSEC, op or bao: both are replaced, and every value is made up."""
import contextlib
import io
import json
import pathlib
import sys
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import desec_tokens  # noqa: E402

VALUE = "made-up-value"


class FakeOp:
    """Stands in for subprocess.run: keeps items in memory and every command line."""

    def __init__(self, items=(), fail=None):
        self.items = {item["title"]: item for item in items}
        self.fail = fail
        self.commands = []

    def __call__(self, command, input=None, **_):
        self.commands.append(command)
        action = command[2]
        if action == self.fail:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="refused")
        if action == "list":
            result = [{"title": title} for title in self.items]
        elif action == "get":
            result = self.items[command[3]]
        else:
            result = json.loads(input)
            self.items[result["title"]] = result
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(result), stderr="")


def fields(item):
    return sorted((field["label"], field["value"]) for field in item["fields"])


class StoreItem(unittest.TestCase):
    def store(self, op):
        with mock.patch.object(desec_tokens.subprocess, "run", op):
            desec_tokens.store_item("app", VALUE, "name: app")
        self.assertNotIn(VALUE, str(op.commands))

    def test_makes_a_missing_item(self):
        op = FakeOp()
        self.store(op)
        self.assertEqual(fields(op.items["app"]), [("notesPlain", "name: app"), ("token", VALUE)])

    def test_replaces_the_token_and_keeps_other_fields(self):
        old = [{"label": "token", "value": "old"}, {"label": "other", "value": "kept"}, {"label": "notesPlain", "value": "x"}]
        op = FakeOp([{"title": "app", "fields": old}])
        self.store(op)
        self.assertEqual(fields(op.items["app"]), [("notesPlain", "name: app"), ("other", "kept"), ("token", VALUE)])

    def test_every_command_names_the_vault(self):
        op = FakeOp([{"title": "app", "fields": []}])
        with mock.patch.object(desec_tokens.subprocess, "run", op):
            desec_tokens.store_item("app", VALUE, "name: app", "Infrastructure")
        self.assertEqual({command[command.index("--vault") + 1] for command in op.commands}, {"Infrastructure"})


class Main(unittest.TestCase):
    def run_main(self, op, token=None):
        calls = []

        def call(_auth, method, path, body=None):
            calls.append((method, path))
            if method == "GET":
                return []
            return {"id": "new-id", "token": VALUE} if path == "/auth/tokens/" else None

        token = token or {"item": "app", "used_by": "a test", "rules": {"example.org": []}}
        out = io.StringIO()
        with (
            mock.patch.object(desec_tokens, "TOKENS", {"app": token}),
            mock.patch.object(desec_tokens, "call", call),
            mock.patch.object(desec_tokens.subprocess, "run", op),
            mock.patch.object(desec_tokens.getpass, "getpass", lambda *_, **__: "login"),
            mock.patch.object(sys, "argv", ["desec_tokens.py", "example.org"]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            try:
                desec_tokens.main()
                failed = False
            except SystemExit:
                failed = True
        self.assertNotIn(VALUE, out.getvalue())
        return failed, calls, out.getvalue()

    def test_stores_a_new_token(self):
        failed, calls, out = self.run_main(FakeOp())
        self.assertFalse(failed)
        self.assertNotIn("DELETE", [method for method, _ in calls])
        self.assertIn("stored at op://Kubernetes/app/token", out)

    def test_stores_home_assistants_in_the_owners_vault(self):
        token = desec_tokens.TOKENS["home-assistant"] | {"rules": {"example.org": []}}
        op = FakeOp()
        failed, _, out = self.run_main(op, token)
        self.assertFalse(failed)
        self.assertEqual({command[command.index("--vault") + 1] for command in op.commands}, {"Infrastructure"})
        self.assertIn("stored at op://Infrastructure/home-assistant-desec/token", out)

    def test_deletes_a_token_it_cannot_store(self):
        failed, calls, out = self.run_main(FakeOp(fail="create"))
        self.assertTrue(failed)
        self.assertIn(("DELETE", "/auth/tokens/new-id/"), calls)
        self.assertNotIn("stored at", out)


if __name__ == "__main__":
    unittest.main()
