"""The few OpenBao HTTP calls the tools here need; shared by apply.py, copy.py and inject.py.

The token comes from BAO_TOKEN or ~/.vault-token (what `bao login` leaves), the address from
BAO_ADDR (default https://bao.greyrock.io). Request bodies go over HTTPS, never on a command
line; errors carry OpenBao's message, which never contains a secret value.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ADDR = os.environ.get("BAO_ADDR", "https://bao.greyrock.io").rstrip("/")


class ApiError(Exception):
    def __init__(self, method: str, path: str, code: int, message: str) -> None:
        super().__init__(f"{method} {path}: HTTP {code}: {message}")
        self.code = code
        self.message = message


def token() -> str:
    t = os.environ.get("BAO_TOKEN", "").strip()
    if not t:
        f = Path.home() / ".vault-token"
        t = f.read_text().strip() if f.exists() else ""
    if not t:
        raise SystemExit('no OpenBao token: log in first (scripts/openbao/README.md, "Owner logins")')
    return t


def quote(path: str) -> str:
    return urllib.parse.quote(path, safe="/")


def api(method: str, path: str, body: dict | None = None) -> dict | None:
    """One request; None for a 404 on GET or LIST, ApiError for any other failure."""
    req = urllib.request.Request(
        f"{ADDR}/v1/{quote(path)}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-Vault-Token": token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        if e.code == 404 and method in ("GET", "LIST"):
            return None
        try:
            errors = json.loads(e.read() or b"{}").get("errors") or []
        except ValueError:
            errors = []
        raise ApiError(method, path, e.code, "; ".join(map(str, errors)) or e.reason) from None
