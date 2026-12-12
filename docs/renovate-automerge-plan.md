# Renovate automerge on Kritika's score — implementation plan

> **For agentic workers:** carry this out with superpowers:executing-plans. Tick each box with a
> dated result line the moment it is verified. Every live change (Forgejo settings, Hermes) is
> stated before it is made. With the runner working, merge only on green CI.

**Goal:** Renovate PRs merge themselves once CI passes and Kritika scores them 5, except high-risk
updates; every PR is held below 5; renovate-steward is retired.

**Architecture:** Kritika scores and gates every PR (`Kritika / Review` fails below 5).
Branch protection on each repo's `main` makes that status and the CI jobs required. Renovate turns
on platform automerge, so Forgejo merges when every required check is green. home-ops keeps a
high-risk list with `automerge: false`.

**Spec:** [renovate-automerge-design.md](renovate-automerge-design.md). This plan and the design
are deleted when the last box is ticked.

## Global constraints

- Repositories in scope: dexd-technitium, esphome-config, home-ops, renovate-config,
  unleashed-voucher-manager. Never dotfiles.
- Kritika: `confidence.model: chatgpt/~luna-latest`, `threshold: 5`, `gate: true` (every PR), no
  `approve`.
- Renovate: `automerge: true`, `automergeType: "pr"`, `platformAutomerge: true`,
  `automergeStrategy: "squash"`, `ignoreTests: false`.
- Order: scoring → branch protection → automerge → steward removal. Each task is verified before
  the next starts.

## Review focus

1. A Renovate PR whose Kritika status is absent when CI goes green must not merge (Task 2's check).
2. A high-risk update scored 5 must not get automerge set (Task 3's check).
3. The owner can merge past a wrong finding (force merge with `apply_to_admins: false`); agents
   never do (Task 2's check).
4. A required context that never runs on some PRs (path filters, skipped jobs) would block those
   PRs forever (Task 2's check).
5. Renovate's own PR to `renovate-config` (it extends itself) must merge under the new rules
   without a CI job besides Kritika (Task 3's check).

---

### Task 1: Kritika scores every PR and gates Renovate's

**Files:** `kubernetes/apps/dev/kritika/app/helmrelease.yaml` (`config.confidence`)

- [x] Check the `pr.author` format on a real Renovate PR (Kritika's dashboard or logs show the
      evaluated `pr`). Use `pr.author == "renovate"` if it matches, otherwise
      `pr.headRef.startsWith("renovate-")`. — 2026-12-12: Kritika logs neither field; in Forgejo
      every Renovate PR is by `renovate` from a `renovate-…` branch, so the gate uses both,
      joined with `||`. Superseded: the owner chose to gate every PR (`gate: true`)
- [x] Find out why dexd-technitium's latest Renovate PR has no `Kritika / Review` status (trigger
      exclusion, webhook, or the repo not served) and fix it. — 2026-12-12: it was not turned on
      in Kritika (`repositories.turned_on = false`); the owner turned it on, first index queued
- [ ] Add under `config`:
      ```yaml
      confidence:
        model: chatgpt/~luna-latest
        threshold: 5
        gate: true
      ```
      PR with `flate test all`, merge on green CI, then read the HelmRelease's Ready condition.
      — 2026-12-12: first with a Renovate-only gate (#1447), HelmRelease Ready at `438e7f68`;
      then `gate: true` with the `AGENTS.md` force-merge rule (this PR)
- [ ] Verify: re-run Kritika on one open Renovate PR (status shows a score) and see a PR below 5
      fail the status. — 2026-12-12: `@lab-assistant review` on #1446 gave
      `kritika: confidence 5/5, no findings`, success; a failing score not seen yet

### Task 2: Branch protection on `main` in the five repositories

Live change per repository, stated before each: a branch protection rule for `main` with
`enable_status_check: true` and these `status_check_contexts`:

| Repository                | Required contexts                                                                                              |
| ------------------------- | -------------------------------------------------------------------------------------------------------------- |
| home-ops                  | `Kritika / Review`, `Lint / actionlint (pull_request)`, `Lint / yamllint (pull_request)`, `Labeler / Labeler (pull_request)` |
| esphome-config            | `Kritika / Review`, `Lint / actionlint (pull_request)`                                                        |
| unleashed-voucher-manager | `Kritika / Review`, `Lint / actionlint (pull_request)`, `Lint / oxfmt (pull_request)`, `Test / test (pull_request)`, `Test / image (pull_request)` |
| dexd-technitium           | same as unleashed-voucher-manager                                                                              |
| renovate-config           | `Kritika / Review`                                                                                             |

- [x] Before each: read the repository's workflow `on:` blocks and confirm every listed job runs on
      every PR to `main` (no `paths` filter, no job-level skip). Drop a context that doesn't.
      — 2026-12-12: every listed job runs on every PR (path checks are step-level only); release
      PRs by `keymaker` get CI too
- [x] Check whether Forgejo treats `skipped` as passing a required context; if so, add home-ops'
      `Docs check / Docs updated (pull_request)`. — 2026-12-12: not tested, and not needed: no
      required context is ever skipped (every one runs on every PR, see above), and Docs check,
      the only job that skips (on Renovate branches), stays unrequired
- [x] Create the rules with `fjo api` (`POST /repos/{owner}/{repo}/branch_protections`),
      `apply_to_admins: false` so the owner can force-merge past a wrong finding.
      — 2026-12-12: rule `main` in all five with the table's contexts, no approvals; direct pushes
      then turned off too (`enable_push: false`, no whitelist), the owner's decision
- [x] Verify on home-ops with this plan's own next PR: the merge button stays blocked while a
      required check is pending, and opens when all are green. — 2026-12-12: #1449's merge box
      showed the four contexts Required and "Some required checks are missing"; its scheduled
      merge held through Kritika's 4/5 and went through at 15:16:31, a second after 5/5

### Task 3: Renovate automerges, home-ops keeps a high-risk list

**Files:** `greyrock-labs/renovate-config` `default.json`; home-ops `.renovate/autoMerge.json5`,
`docs/operations.md` (Renovate section)

- [x] home-ops PR first (so the high-risk list exists before automerge turns on): replace
      `.renovate/autoMerge.json5` with `automerge: false` rules:
      - `matchFileNames`: `kubernetes/talos/**`, `kubernetes/apps/kube-system/cilium/**`,
        `kubernetes/apps/flux-system/flux-instance/**`, `kubernetes/apps/flux-system/flux-operator/**`,
        `kubernetes/apps/database/cloudnative-pg/**`, `kubernetes/components/cnpg/**`,
        `kubernetes/apps/miroir-system/**`, `kubernetes/apps/system/kopiur/**`,
        `kubernetes/components/kopiur/**`, `docker/fluxer/**`
      - `matchPackageNames`: `ghcr.io/kimdre/doco-cd`, `/siderolabs/`, `/kubelet/`
      Update `docs/operations.md`'s Renovate section to describe the new flow. — 2026-12-12:
      #1449, with `/cloudnative-pg/` added to the packages
- [x] renovate-config PR: add the Global-constraints automerge settings to `default.json`, merged
      after this repository's high-risk list. Its top-level `automergeType: "pr"` overrides the
      `:automergeBranch` that home-operations' preset extends, so Renovate never pushes to `main`;
      dotfiles, which has no branch protection, gets `automerge: false` by `matchRepositories`
      (greyrock-labs/renovate-config#6). — 2026-12-12: merged 15:20 by the owner's admin override
      (Kritika 4/5, no findings: it cannot see branch protection from that repository). The
      dotfiles rule was dropped: dotfiles is not onboarded (its onboarding PR was closed), so no
      preset applies there; the README says what to do before onboarding it
- [ ] Verify with Renovate's next run: an open low-risk Renovate PR in home-ops shows Forgejo's
      scheduled auto-merge and merges once its checks are green; a high-risk one (any open
      Talos/Flux/CNPG PR, or the next to appear) has no auto-merge set. Note one merge in each
      other repository as it happens.

### Task 4: Retire renovate-steward

**Files:** delete `kubernetes/apps/ai/hermes/renovate-steward-design.md`; modify
`kubernetes/apps/ai/hermes/README.md` (drop the section), `AGENTS.md` (Renovate section and the
merge rule naming the steward), `docs/operations.md`, `docs/overview.md`, `docs/apps.md`,
`docs/plan.md` (Later item)

- [x] Live change, stated first: in the Hermes pod, delete cron job `3b0601c27467` (verb from `hermes cron --help`) under
      `HERMES_HOME=/opt/data/profiles/renovate-steward`, then delete
      `/opt/data/profiles/renovate-steward/`. Check `agent-smith`'s token isn't used elsewhere
      before deciding anything about it. — 2026-12-12: `hermes cron remove 3b0601c27467`, then
      `hermes profile delete -y renovate-steward` (stopped its gateway, removed the directory);
      `agent-smith` and its token left untouched. Done early: the steward's 15:21 run merged
      #1429, #1441 (kopiur, on the high-risk list; deployed healthy) and #1446 and left their
      branches, which were deleted with dexd-technitium's two older ones
- [x] Docs PR: the file changes above; `grep -rni steward` returns only history (plan entries).
      — 2026-12-12: this PR
- [ ] Verify: `hermes cron list` no longer shows the job; the next hour's :20 passes with no
      steward comment on any PR.
- [ ] Delete this plan and the design; tick the Later item in `docs/plan.md`.
