#!/usr/bin/env python3
"""Replace `kv:kv:<path>:<key>` references in stdin with values from OpenBao; write stdout.

The OpenBao counterpart of `op inject` for rendering the Talos templates (stage 8 wires it into
.justfile's `template` recipe): `minijinja-cli <template> | scripts/openbao/inject.py`. The
reference format is doco-cd's (docs/plan.md, "Layout in OpenBao"), optionally with a namespace,
`kv:<namespace>:kv:<path>:<key>`. A reference ends at whitespace, a quote or the end of the line.
Each distinct path is read once. A missing path or key fails the whole run, and nothing is
written then, so a half-rendered config never reaches a node.

The output carries secrets: send it to talosctl or a pipe, never to a file in the repository or
a log. kv/admin/talos needs the owner's login (README.md, "Owner logins"); agents cannot read it.
"""

from __future__ import annotations

import re
import sys

from baoapi import ApiError, api

REF = re.compile(r"kv:(?:([A-Za-z0-9_-]+):)?([A-Za-z0-9_-]+):([^:\s'\"]+):([^:\s'\"]+)")


def main() -> None:
    if len(sys.argv) > 1:
        sys.exit(__doc__)
    text = sys.stdin.read()
    cache: dict[tuple[str | None, str, str], dict[str, str]] = {}

    def value(m: re.Match) -> str:
        namespace, mount, path, key = m.groups()
        where = (namespace, mount, path.strip("/"))
        if where not in cache:
            if namespace:
                raise SystemExit(f"{m.group(0)}: namespaces are not used here")
            r = api("GET", f"{mount}/data/{where[2]}")
            if r is None or not (r.get("data") or {}).get("data"):
                raise SystemExit(f"{m.group(0)}: no secret at {mount}/{where[2]}")
            cache[where] = r["data"]["data"]
        if key not in cache[where]:
            raise SystemExit(f"{m.group(0)}: {mount}/{where[2]} has no key {key!r}")
        return str(cache[where][key])

    out = REF.sub(value, text)
    sys.stdout.write(out)


if __name__ == "__main__":
    try:
        main()
    except ApiError as e:
        sys.exit(str(e))
