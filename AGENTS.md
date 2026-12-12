# Repository instructions

This file is the canonical, agent-independent source of repository policy. Essential rules live here directly; do not rely on agent-specific import syntax to load them.

## Repository map

- `kubernetes/apps/<namespace>/<app>/`: application Flux Kustomizations, HelmReleases, chart sources, and configuration.
- `kubernetes/flux/cluster/`: Flux entry point and cluster-wide application patches.
- `kubernetes/components/`: reusable Kustomize components, including namespaces, CloudNativePG, and backups.
- `kubernetes/talos/`: Talos templates, node overrides, version declarations, and operational recipes.
- `kubernetes/bootstrap/`: cluster bootstrap configuration and recipes.
- `docker/` and `ansible/`: Docker-host applications and host provisioning.
- `.forgejo/workflows/`: CI (lint, labels); AI PR review is done by kritika (`kubernetes/apps/dev/kritika/`, repository settings in `.kritika.yaml`); `.renovate/`: dependency-update presets.
- `.mise.toml`: tool versions and environment; `.justfile` and `mod.just` files: operational commands.

## Project conventions

- This repository manages live infrastructure through GitOps. Flux can reconcile changes under `kubernetes/` soon after merge. Consider rendered resources and deployment impact, not only the source diff.
- Kubernetes applications live under `kubernetes/apps/<namespace>/<app>/`. Follow existing neighboring applications rather than assuming a shared-base or multi-cluster overlay layout.
- `metadata.namespace` is intentionally omitted on application HelmReleases and Flux Kustomizations. Namespace kustomizations at `kubernetes/apps/<namespace>/kustomization.yaml` set the namespace of the Flux Kustomizations; each application's Flux Kustomization sets `spec.targetNamespace` for its deployed resources. Do not add redundant namespaces or flag their absence without checking that chain.
- Prefer immutable `@sha256:` digests for container images; Renovate maintains them. A hand-made version bump uses the plain version tag: do not add a digest or hold the PR as a draft waiting for one, and leave other images' digests alone. OCI Helm chart sources use `OCIRepository.spec.ref.tag` or a version selector; do not apply the container-image digest convention to chart references.
- For dependency reviews, verify upstream changes using available read-only release notes, changelogs, source comparisons, or image metadata. Helm chart and container-image reviews require upstream evidence, not only Renovate's description. Report unavailable evidence as unverified; never invent tool results or compatibility claims.
- When editing YAML, read `.agents/instructions/sorting.instructions.md` and preserve its Kubernetes and app-template ordering conventions. Avoid unrelated sorting churn, and do not reorder configuration embedded in string fields.
- Application workloads normally use Flux HelmReleases with `spec.chartRef` pointing to a per-app `OCIRepository` in `ocirepository.yaml`. Follow the add-app skill for scaffolding; existing raw manifests and operator-managed resources are not automatically violations.
- Documentation states a version number only when the version is part of the fact ("X fails before 1.1.0", "removed in 1.1.0"); never to record what is deployed or was reviewed.
- Keep component-specific documentation alongside its configuration. Do not copy another home-ops repository's paths, architecture, or operational commands without checking this tree.
- Every change updates the documentation it makes stale (`docs/`, the README next to the configuration, host READMEs, this file, skills) in the same pull request. A change to `kubernetes/`, `docker/`, `ansible/` or the `just` recipes that touches no Markdown is blocked unless a commit message or the PR description has a line `Docs: none - <reason>`, used only when nothing documented changed. `.forgejo/scripts/docs_check.py` enforces this as a Claude Code and Codex hook on `git push` and PR creation (`.claude/settings.json`, `.codex/hooks.json`) and as the `Docs check` CI job (Renovate branches exempt). Codex hooks must be reviewed and trusted through `/hooks` before they run; kritika reviews for stale statements with `.agents/rules/docs-current.md`.

## Secrets and operational safety

- Never commit plaintext credentials, resolved secrets, kubeconfigs, or Talos client configuration. Kubernetes application secrets normally come from External Secrets backed by 1Password; keep secret values out of inline Helm values.
- Talos templates intentionally contain `op://` references resolved at runtime through `op inject`. Docker-host and Ansible workflows also use 1Password; follow their existing mechanisms rather than requiring Kubernetes External Secrets outside Kubernetes.
- Local template rendering can resolve real credentials. Do not include resolved output in logs, responses, or committed files.
- Treat persistent-volume changes, CloudNativePG bootstrap/recovery and object-store settings, backup policies, resource renames, and Flux `prune`/`suspend` changes as potential data-loss or availability risks. Inspect affected consumers and rendered changes before recommending them.
- CloudNativePG components live under `kubernetes/components/cnpg/`. Read the existing cluster configuration and `just k8s seed-cnpg` recipe before changing bootstrap behavior; do not replace recovery with `initdb` as a generic fix.
- Repository edits do not authorize live infrastructure changes. Do not apply, reconcile, upgrade, delete, reset, or seed infrastructure unless the user explicitly requests that operation. The one standing exception is suspending and resuming a stuck Flux object, described under Deployment and Flux.

## How work is expected to happen

These apply to every agent working in this repository or on the infrastructure it describes.

### Scope and approval

- Do what was asked and stop. A stated purpose is context, not a list of extra tasks. A question ("can you X?") gets an answer, not the action.
- Before changing any live setting, state the exact change (setting, old → new value, host or resource) and wait for a go. One confirmed change at a time; never add a second change that was not named. A question about a pending change cancels any earlier approval.
- When the owner names the cause and the fix, apply the equivalent fix directly. Do not re-diagnose or argue about wording.
- Accept what the owner says is set or observed. Disagree briefly, with evidence, when it matters.
- Ask only what blocks the very next step. Use placeholders or check things yourself for anything later.

### Facts and verification

- Never state something you have not checked. Verify against the repository, the live system or the source of truth (NetBox for the network) before stating or asking.
- Before calling a scheduled job broken, compare the time of the change with its last and next run.
- Report what was verified and how. Leave out caveats and follow-ups nobody would act on; check leftovers yourself instead of listing them.

### Changes and pull requests

- All changes reach `main` through a pull request on Forgejo. A merge deploys immediately (see below).
- When the owner approved the change, merge its PR once CI passes and report the merge; do not ask again. Ask before merging when the PR goes beyond what was approved, CI or review flags a problem, the change carries a data-loss or availability risk listed under Secrets and operational safety, or the PR is a dependency update the owner did not request (Renovate PRs are merged only when the owner picks them). A review finding you verified as not applicable and answered on the thread does not count as a flagged problem.
- Merges are squash merges and delete the branch.
- Kritika scores every PR, and `Kritika / Review` fails below 5. Never force-merge past a failing or pending check (the `force_merge` option or the admin merge in the web UI), even though agents act as an admin: only the owner overrides, or says so for that PR. A finding verified as not applicable is answered on the thread and re-run with `@lab-assistant review`.
- Keep separate substantive changes in separate PRs. Small documentation follow-ups ride along in the next related PR instead of getting their own. Amend and force-push your own unmerged branch rather than adding fixup commits.
- Before pushing, `git status` must be clean: local renders read the working tree and pass even when a new file was never committed.
- When something is renamed or replaced, find every reference to the old name and fix it in the same change.
- Imports from other repositories are reproduced exactly, including formatting, renames and removals; only repository-specific values (hostnames, IPs, domains, network paths) change. Commit messages do not mention where an import came from.
- Tooling built for a task (generators, check scripts) is committed next to the documentation it supports, never left only in scratch space.

### Deployment and Flux

- Merge is deploy: a Flux webhook refreshes the source on merge and every Kustomization reconciles. Do not run `flux reconcile` or force a sync after a merge.
- After a merge, read the Flux object's status (HelmRelease or Kustomization conditions and events) once its last applied revision matches the merge commit. Report it applied and verified, or report the real failure and fix it.
- Standing exception: a Kustomization or HelmRelease that stays failed after its cause is cleared (for example after a node reboot) is suspended and resumed right away, without asking. Any other reconcile, suspend or resume needs an explicit request.
- Changes made with `kubectl` to Flux-managed objects are reverted on the next apply. To hold a change (for example stopping writers during a migration), scale the workload down, and scale Flux down too if it has to stick. After a cutover, verify every consumer, reading and writing.
- `docker/` changes are deployed by doco-cd, which polls `main`. Removing or renaming a stack directory deletes the running stack. Ansible playbooks are run by hand, as written.
- One-time cleanup (files, containers or config an earlier version left on a host) is done manually, never as a playbook task. Playbooks describe only the desired state.

### Renovate

- renovate-steward (a Hermes cron job; design in `kubernetes/apps/ai/hermes/renovate-steward-design.md`) tiers every open Renovate PR. Tier 1 it merges; tier 2 it migrates on the PR branch and leaves for review; tier 3 it comments on and leaves for the owner. Its rules are not overridden by other agents: do not merge, re-tier, relabel or push to a PR it is handling unless the owner says to for that PR.
- PRs the steward leaves for the owner are worked on together with the owner, following the renovate-review skill. Merge only when told.

### Live systems

- With an exact change approved, agents may change network gear, NetBox, Home Assistant and the cluster (`kubectl`) directly. Prefer the purpose-built tools (MCP servers) over SSH or raw API calls where they exist.

### Network and inventory

- NetBox is the source of truth for network inventory. Every change to a device, IP, VLAN, port, cable, DNS record or DHCP reservation is also made in NetBox in the same task. DHCP reservations exist only in NetBox and are synced to Kea; never commit Kea configuration or MAC addresses.

### Secrets

- Never run commands that dump configuration, environment or objects wholesale where secrets may appear. Query only the fields needed.
- Use the read-only 1Password service account for secret lookups where it is available.

### Communicating with the owner

- Every message that asks the owner to run something includes the exact commands, as a code block without extra commentary. The owner's shell is fish.
- That includes 1Password: a step the owner does in 1Password (restore a field, create a service account, store a token) comes as the exact `op` commands, written so no secret is printed, never only as the result to reach. Where the CLI cannot do it (restoring an item version), give the exact path in the app.
- Do not go quiet during long work: report progress in short steps and never block for minutes without saying what you are waiting on.

## Validation

Use the repository's mise-managed tools and inspect `just --list` for available recipes. Note that `mise install` has an Ansible Galaxy post-install hook; it is not a read-only validation command.

For Kubernetes manifest changes, inspect the rendered impact when tools and network access permit:

```sh
flate test all --path ./kubernetes/flux/cluster
flate diff all --path ./kubernetes/flux/cluster --base origin/main
```

These commands may fetch upstream sources. They do not replace checking CRDs, secrets, or runtime behavior omitted from rendered output. For documentation-only changes, targeted reference and whitespace checks are sufficient. Report which checks ran and any validation gaps; do not claim an unavailable render or test passed.

For Talos/Kubernetes upgrades, read `kubernetes/talos/version.yaml` and the relevant templates/recipes. Verify the target Kubernetes version against the specific Talos release's published support matrix and cite it in reviews; an unchecked pairing is unverified, not implicitly compatible.

## Task guidance

Read the matching skill before performing these tasks:

- Add a Kubernetes application: `.agents/skills/add-app/SKILL.md`.
- Deploy or change an application on a Docker host: `.agents/skills/add-docker-app/SKILL.md`.
- Review a Renovate update: `.agents/skills/renovate-review/SKILL.md`.
- Review a pull request: also read `.agents/instructions/pr-review.instructions.md`. Renovate guidance supplements, rather than replaces, the general review procedure.

Detailed task guidance does not grant tool permissions or override repository policy. CI consumers must explicitly load the applicable guidance; Markdown references are not automatic includes.

## Instruction ownership

- Keep shared policy in this file, task workflows in `.agents/skills/`, detailed conditional guidance in `.agents/instructions/`, and kritika review rules in `.agents/rules/`. Do not duplicate policy in task files.
- `CLAUDE.md` and `.claude/skills` are compatibility symlinks to the canonical instructions and skills. Keep agent-specific directories limited to adapters and configuration, not alternative copies of shared guidance.
- Keep personal model preferences, credentials, permissions, and MCP configuration in user-level configuration, synchronized through dotfiles or another user-configuration mechanism when needed across machines. The existing `.codex/config.toml` is a legacy exception pending migration to that mechanism.
