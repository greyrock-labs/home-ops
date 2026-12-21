# Repository instructions

Canonical, agent-independent repository policy. `CLAUDE.md` and `.claude/skills` are symlinks to it and to `.agents/skills/`. Shared policy lives here, task workflows in `.agents/skills/`, conditional guidance in `.agents/instructions/`, kritika rules in `.agents/rules/`; do not duplicate policy elsewhere. Personal preferences, credentials, permissions and MCP config belong in user-level config, not this repo (`.codex/config.toml` is a legacy exception).

## Project conventions

- GitOps: Flux reconciles `kubernetes/` soon after merge, so consider rendered resources and deployment impact, not only the source diff. Apps live in `kubernetes/apps/<namespace>/<app>/`; follow neighboring apps. There is no shared-base or multi-cluster overlay layout.
- `metadata.namespace` is intentionally omitted on app HelmReleases and Flux Kustomizations: the namespace kustomization sets the Kustomization's namespace and each app's Kustomization sets `spec.targetNamespace`. Do not add or flag namespaces without checking that chain.
- Prefer `@sha256:` image digests (Renovate maintains them). A hand-made bump uses the plain version tag: no digest, no draft waiting for one, leave other digests alone. Helm chart sources use `OCIRepository.spec.ref.tag` or a version selector, never digests.
- Workloads normally use a HelmRelease with `spec.chartRef` to a per-app `OCIRepository` (see the add-app skill). Existing raw manifests and operator-managed resources are not violations.
- Editing YAML: read `.agents/instructions/sorting.instructions.md`, avoid unrelated sorting churn, never reorder config embedded in string fields.
- Dependency reviews need upstream evidence (release notes, changelogs, source diffs, image metadata), not only Renovate's description. Report missing evidence as unverified; never invent tool results or compatibility claims.
- Docs state a version only when it is part of the fact ("fails before 1.1.0"), never to record what is deployed or reviewed. Keep component docs beside their configuration; do not copy another home-ops repository's paths, architecture or commands without checking this tree.
- Every change updates the docs it makes stale (`docs/`, READMEs, this file, skills) in the same PR. A change to `kubernetes/`, `docker/`, `ansible/` or `just` recipes with no Markdown is blocked unless a commit message or the PR description has `Docs: none - <reason>`. `.forgejo/scripts/docs_check.py` enforces this as a Claude Code and Codex hook on push and PR creation (`.claude/settings.json`, `.codex/hooks.json`; Codex hooks need trust via `/hooks`) and as the `Docs check` CI job (Renovate branches exempt). Kritika checks staleness with `.agents/rules/docs-current.md`.

## Secrets and operational safety

- Never commit plaintext credentials, resolved secrets, kubeconfigs or Talos client config. Secrets live in OpenBao on the NAS (`scripts/openbao/README.md`): app secrets come from External Secrets (ClusterSecretStore `openbao`), never inline Helm values; doco-cd, the Ansible playbooks and the Talos templates use `kv:kv:<path>:<key>` references (the last two resolved by `scripts/openbao/inject.py`). Nothing automated reads 1Password; it holds OpenBao's break-glass material and the owner's own logins, which only the owner reads.
- Local template rendering can resolve real credentials: keep resolved output out of logs, responses and commits. Never run commands that dump config, environment or objects wholesale; query only needed fields. Agents read secrets through their own OpenBao login (`.agents/instructions/openbao.instructions.md`), never the owner's token without his go.
- Persistent-volume changes, CloudNativePG bootstrap/recovery and object-store settings, backup policies, resource renames, and Flux `prune`/`suspend` changes risk data loss or availability: inspect consumers and rendered changes first. For CloudNativePG (`kubernetes/components/cnpg/`) read the cluster config and `just k8s seed-cnpg` first; never replace recovery with `initdb`.
- Repository edits do not authorize live changes. Do not apply, reconcile, upgrade, delete, reset or seed infrastructure unless explicitly requested (one exception: stuck Flux objects, below).

## How work is expected to happen

### Scope and approval

- Do what was asked and stop. A stated purpose is context, not extra tasks. A question ("can you X?") gets an answer, not the action.
- Before a risky live change (data loss, outage, irreversible), state the exact change (setting, old → new value, host or resource) and wait for a go. One confirmed change at a time; a question about a pending change cancels earlier approval. Cheap, reviewable changes (a PR, a scaled-down limit) do not wait: make them and report.
- A named cause and fix, or a problem plus "fix it" ("reduce the count"), authorizes the whole fix including values: take them from a reference the owner names or from measurements, state the choice in one line afterwards, never ask which number to use. Do not re-diagnose or argue about wording.
- Never end a turn with an offer, menu or "do you want X or Y" for work that can be done now. Ask only when the very next step is impossible without the answer; use placeholders or check things yourself for later steps.
- When asked why something is slow or broken, measure it (Prometheus, logs, kubectl) in the same turn. "I haven't measured that" is never a final answer.
- Accept what the owner says is set or observed; disagree briefly, with evidence, when it matters.

### Facts and verification

- Never state what you have not checked: verify against the repository, the live system or NetBox before stating or asking.
- Before calling a scheduled job broken, compare the change time with its last and next run.
- Report what was verified and how. Omit caveats and follow-ups nobody would act on; check leftovers yourself.

### Changes and pull requests

- All changes reach `main` through a Forgejo PR; squash merge, branch deleted. A merge deploys immediately.
- When the owner approved the change, merge once CI passes and report it. Ask first only when the PR goes beyond what was approved, CI or review flags a problem, it carries a data-loss or availability risk (above), or it is a dependency update the owner did not request. A review finding you verified as not applicable and answered on the thread is not a flagged problem.
- Kritika scores every PR; `Kritika / Review` fails below 5 on Renovate PRs only. Never force-merge past a failing or pending check (`force_merge`, web-UI admin merge), even as admin: only the owner overrides, per PR. Answer a not-applicable finding on the thread and re-run with `@lab-assistant review`.
- Separate substantive changes go in separate PRs; small docs follow-ups ride in the next related PR. Amend and force-push your own unmerged branch instead of adding fixups.
- Before pushing, `git status` must be clean: local renders read the working tree and pass even when a new file was never committed.
- On a rename or replacement, fix every reference to the old name in the same change.
- Imports from other repositories are reproduced exactly (formatting, renames, removals); only repository-specific values (hostnames, IPs, domains, paths) change. Commit messages do not name the source.
- Tooling built for a task (generators, check scripts) is committed beside the docs it supports, never left in scratch space.

### Deployment and Flux

- Merge is deploy: a Flux webhook refreshes the source and every Kustomization reconciles. Never run `flux reconcile` or force a sync after a merge. Once the object's last applied revision matches the merge commit, read its conditions and events; report applied and verified, or the real failure, and fix it.
- Standing exception: a Kustomization or HelmRelease still failed after its cause is cleared (e.g. after a node reboot) is suspended and resumed right away, without asking. Any other reconcile, suspend or resume needs an explicit request.
- `kubectl` changes to Flux-managed objects are reverted on the next apply. To hold a change (e.g. stopping writers during a migration), scale the workload down, and Flux too if it must stick. After a cutover, verify every consumer, reading and writing.
- `docker/` is deployed by doco-cd, which polls `main`; removing or renaming a stack directory deletes the running stack. Ansible playbooks are run by hand, as written.
- One-time cleanup (leftovers of an earlier version) is done manually, never as a playbook task; playbooks describe only desired state.

### Renovate

- Renovate PRs automerge once Kritika scores 5 and required checks pass; high-risk updates (`.renovate/autoMerge.json5`) never do. Agents do not merge, relabel or push to an open Renovate PR unless the owner says so for that PR. Open ones (score below 5, or high-risk) are worked with the owner via the renovate-review skill.

### Live systems and network

- With an exact change approved, agents may change network gear, NetBox, Home Assistant and the cluster (`kubectl`) directly; prefer purpose-built tools (MCP servers) over SSH or raw API calls.
- NetBox is the source of truth for network inventory: every change to a device, IP, VLAN, port, cable, DNS record or DHCP reservation is also made in NetBox in the same task. Reservations exist only in NetBox and sync to Kea; never commit Kea config or MAC addresses.

### Communicating with the owner

- A message asking the owner to run something gives the exact commands in a code block, no commentary. The owner's shell is fish. That includes OpenBao and 1Password steps (store a token, restore a field): exact `bao` or `op` commands that print no secret, or the exact app path where the CLI cannot.
- Do not go quiet during long work: report progress in short steps; never block for minutes without saying what you wait on.

## Validation

Use mise-managed tools and `just --list` (`mise install` runs an Ansible Galaxy hook; it is not read-only). For Kubernetes manifest changes, inspect rendered impact when tools and network allow:

```sh
flate test all --path ./kubernetes/flux/cluster
flate diff all --path ./kubernetes/flux/cluster --base origin/main
```

These may fetch upstream sources and do not replace checking CRDs, secrets or runtime behavior omitted from the render. Docs-only changes need targeted reference and whitespace checks. Report which checks ran and any gaps; never claim an unavailable render or test passed. Talos/Kubernetes upgrades: read `kubernetes/talos/version.yaml` and cite the target Kubernetes version against the Talos release's published support matrix; an unchecked pairing is unverified.

## Task guidance

Read the matching file first: add a Kubernetes app `.agents/skills/add-app/SKILL.md`; Docker-host app `.agents/skills/add-docker-app/SKILL.md`; Renovate update `.agents/skills/renovate-review/SKILL.md`; PR review also `.agents/instructions/pr-review.instructions.md`; reading or writing OpenBao `.agents/instructions/openbao.instructions.md`. These grant no tool permissions and do not override policy; CI consumers must load them explicitly.
