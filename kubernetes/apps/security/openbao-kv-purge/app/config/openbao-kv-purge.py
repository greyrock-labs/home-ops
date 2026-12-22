#!/usr/bin/env python3
"""Hard-delete OpenBao KV v2 paths that have been soft-deleted for longer than the retention.

A path qualifies when its current version carries a deletion_time older than RETENTION_DAYS
and the version is not destroyed. Its metadata is then deleted (`bao kv metadata delete`),
which removes every version and the path itself. Paths whose current version is live are
never touched, whatever the state of older versions.

Logs in with Kubernetes auth (role ROLE, the pod's projected service-account token). Reads
only metadata: no secret value is ever requested. Prints each purged path; set DRY_RUN=true to
list what would go without deleting, KV_PREFIX to walk one folder only (RETENTION_DAYS may be
fractional, for a test). Exits non-zero if any request failed.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ADDR = os.environ.get("BAO_ADDR", "https://bao.greyrock.io").rstrip("/")
MOUNT = os.environ.get("KV_MOUNT", "kv").strip("/")
ROLE = os.environ["ROLE"]
JWT_FILE = os.environ.get("JWT_FILE", "/var/run/secrets/openbao/token")
RETENTION = timedelta(days=float(os.environ.get("RETENTION_DAYS", "30")))
# Only paths under kv/<KV_PREFIX> (e.g. "test/"); empty means the whole mount.
PREFIX = os.environ.get("KV_PREFIX", "").lstrip("/")
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

token = ""
list_errors = 0


def api(method: str, path: str, body: dict | None = None, query: str = "") -> dict | None:
    url = f"{ADDR}/v1/{path}" + (f"?{query}" if query else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if token:
        req.add_header("X-Vault-Token", token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        errors = json.loads(e.read() or b"{}").get("errors", [])
        raise RuntimeError(f"{method} {path}: HTTP {e.code} {errors}") from None
    return json.loads(raw) if raw else {}


def walk(prefix: str = "") -> list[str]:
    """Every key under kv/metadata/<prefix>, recursively. A folder that cannot be listed is
    reported and counted as an error; the rest of the tree is still walked."""
    global list_errors
    try:
        res = api("GET", f"{MOUNT}/metadata/{urllib.parse.quote(prefix)}", query="list=true")
    except Exception as e:
        list_errors += 1
        print(f"error: listing {MOUNT}/{prefix}: {e}", file=sys.stderr)
        return []
    keys = ((res or {}).get("data") or {}).get("keys", [])
    out: list[str] = []
    for k in keys:
        if k.endswith("/"):
            out.extend(walk(prefix + k))
        else:
            out.append(prefix + k)
    return out


def parse_time(s: str) -> datetime:
    # RFC 3339 with up to nanoseconds; datetime takes at most microseconds.
    s = re.sub(r"(\.\d{6})\d+", r"\1", s).replace("Z", "+00:00")
    return datetime.fromisoformat(s)


def main() -> int:
    global token
    with open(JWT_FILE) as f:
        jwt = f.read().strip()
    login = api("POST", "auth/kubernetes/login", {"role": ROLE, "jwt": jwt}) or {}
    token = login["auth"]["client_token"]

    now = datetime.now(timezone.utc)
    cutoff = now - RETENTION
    purged = 0
    paths = walk(PREFIX)
    failed = list_errors
    for path in paths:
        try:
            meta = (api("GET", f"{MOUNT}/metadata/{urllib.parse.quote(path)}") or {}).get("data")
            if not meta:
                continue
            current = (meta.get("versions") or {}).get(str(meta.get("current_version")), {})
            deleted = current.get("deletion_time") or ""
            if not deleted or current.get("destroyed"):
                continue
            when = parse_time(deleted)
            if when > cutoff:
                continue
            age = (now - when).days
            if DRY_RUN:
                print(f"would purge {MOUNT}/{path} (soft-deleted {deleted}, {age}d ago)")
            else:
                api("DELETE", f"{MOUNT}/metadata/{urllib.parse.quote(path)}")
                print(f"purged {MOUNT}/{path} (soft-deleted {deleted}, {age}d ago)")
            purged += 1
        except Exception as e:  # keep going; report at the end
            failed += 1
            print(f"error: {MOUNT}/{path}: {e}", file=sys.stderr)

    try:
        api("POST", "auth/token/revoke-self")
    except Exception as e:
        print(f"warning: token revoke failed: {e}", file=sys.stderr)

    verb = "would purge" if DRY_RUN else "purged"
    print(f"checked {len(paths)} paths, {verb} {purged}, {failed} errors "
          f"(retention {RETENTION}, prefix {MOUNT}/{PREFIX})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
