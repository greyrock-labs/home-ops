---
paths: ["kubernetes/**", "docker/**", "ansible/**", ".justfile", "**/mod.just"]
---

Documentation must stay true after this change. Check the Markdown that describes what the
change touches: `docs/` (start from `docs/README.md`, which indexes it), the README next to
the changed configuration, the host READMEs under `docker/<host>/`, `AGENTS.md` and the
skills under `.agents/skills/`.

Report as a finding every statement the change makes false: a renamed or removed host, app,
path, hostname, IP address, 1Password item or field, schedule, retention, port, Ansible tag,
alert name or command, and every new app, host, stack, alert or backup that the existing docs
list but this change does not add. Quote the stale sentence and name its file and line.

A pull request that touches documentation is not automatically compliant: check that the
right documents changed. A `Docs: none - <reason>` line is acceptable only when no
documentation describes what changed; if one does, report it.

Renovate's version, digest and chart bumps need no documentation change unless the docs
state the version.
