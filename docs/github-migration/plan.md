# Moving from Forgejo to GitHub

Every repository in `greyrock-labs` moves from Forgejo (`git.greyrock.io`) to
[github.com/greyrock-labs](https://github.com/greyrock-labs). What is left behind is collected in the
[cleanup list](cleanup.md), and nothing on that list is removed until the owner says the move is settled.

**Why:** the Forgejo runners are not worth keeping, and Claude Code's cloud sessions need repositories on GitHub.

**Status:** stages 1 and 2 done (2026-12-28). **Next step:** stage 3.

## How this work runs

- **One session per stage**, to keep each session's context small. A session reads this section, the decisions, "Moving
  a repository" and its own stage, and does not start the next one.
- Tick a box when its result has been checked, with one line under it saying what was found.
- A session ends by updating this plan (ticks, **Status**, **Next step**, anything the next session must know), merging
  that, and giving the owner a prompt for the next session as the last thing in its message. The prompt names the
  directory to start in, the stage, and anything still open. What the next session needs is in this plan, not only in
  the prompt.
- A stage that turns out too big stops at a finished step and hands over the same way.
- Steps marked **Owner** need an account, a purchase, an admin setting or a secret that only the owner handles. The
  agent gives the exact clicks or commands when the stage reaches them.
- A leftover goes on the [cleanup list](cleanup.md) in the same pull request that creates it.
- Until a repository moves, it works as it does today: pull requests on Forgejo, as `tank`.
- This plan and the cleanup list are public. No secret values, session contents or memory exports go in them.
- When the cleanup is finished, both files are deleted and the lasting facts live in the normal docs.

## Decisions

| Subject | Decision |
| --- | --- |
| Order | `renovate-config` and `esphome-config` (trial), `unleashed-voucher-manager`, `nix-config`, `pocket-id-provision`, `home-ops` last |
| Visibility | Public, except `pocket-id-provision`. `dotfiles` and `dexd-technitium` stay archived and are not migrated |
| GitHub plan | Free until the move is settled, then Team. Only the enforced rules on the private `pocket-id-provision` need it. The agent's account counts as a second user |
| Agent identity | Its own account, `greyrock-agent-smith`: write access, not an admin. Never the owner's account. The same rules apply locally and in cloud sessions |
| Runners | GitHub's hosted runners for everything except `nix-config`, which uses actions-runner-controller (ARC) on `k8s-02` |
| Outside pull requests | Workflows wait for approval for **all** outside contributors, on every repository |
| Renovate | The hosted Mend app, set up as in [onedr0p/home-ops](https://github.com/onedr0p/home-ops) |
| Kritika | A GitHub App, with the whole site on `envoy-external` behind its Pocket ID sign-in |
| konflate | Dropped. CI runs `flate` and checks that new images exist |
| Hermes | Not migrated. Its future is open, and it loses its Forgejo access when Forgejo stops |
| History | Git history is already on GitHub. Pull requests and issues are not imported; they stay in Forgejo's last backup |

### Rules on `main`

These match Forgejo today unless noted.

| Repository | Required checks |
| --- | --- |
| `home-ops`, `esphome-config`, `unleashed-voucher-manager` | `Kritika / Review`, `Build Success` |
| `renovate-config` | `Kritika / Review` |
| `nix-config` | `Build Success`. Kritika reviews but is not required |
| `pocket-id-provision` | None, but a pull request with the owner's approval is required once the organization is on Team (new; it has no protection today) |

One ruleset named `Main` on each default branch:

- a pull request is required, with 0 approvals (1 on `pocket-id-provision`);
- squash is the only merge method (Forgejo allows all of them, with squash as the default);
- force pushes and deletion are blocked;
- branches do not have to be up to date before merging, or every merge would restart the checks of all the others;
- the bypass list holds only the repository admin role, for pull requests only. That keeps the owner's per-PR override.

`Build Success` is the last job of each CI workflow. It fails when any job before it failed or was cancelled, and
passes when they passed or were skipped. The docs check becomes a required check this way, which it is not today.

### Credentials

Every consumer gets its own, recorded as [AGENTS.md](../../AGENTS.md) and the owner's rules require: label, issuer,
where it is stored, who uses it.

| Credential | Permissions | Stored at |
| --- | --- | --- |
| Agent token, local sessions | Contents, pull requests, issues and workflows: write. Actions and commit statuses: read. All repositories, so the team decides where it can write | `kv/workstation/github-agent-smith` |
| Agent login, cloud sessions | Whatever `/web-setup` requires, for the same account but as a separate login | The owner's Claude account |
| Kritika App | As its [setup guide](https://kritika.home-operations.com/setup/) lists | `kv/cluster/github-kritika` |
| ARC App, installed on `nix-config` only | Administration: write, metadata: read (what ARC needs to register on one repository) | `kv/cluster/github-arc-nix-config` |
| Release App, on `unleashed-voucher-manager` only | Contents, pull requests: write | Actions secrets there |
| Desktop update App, on `nix-config` only | Contents, pull requests: write | Actions secrets there |
| Flux deploy key for `pocket-id-provision` | Read-only | `kv/cluster/github-pocket-id-provision-flux` |

The agent token is named `claude-code-local` and expires 2027-12-28; the organization allows at most 365 days. GitHub's
documentation lists no checks permission for this kind of token. It reads check results on public repositories without one
(tested); on the private `pocket-id-provision` that is untested.

App names are unique across GitHub, so each gets a `greyrock-` prefix. The two CI Apps exist because a pull request
opened with a workflow's automatic token does not start CI by itself.

## Moving a repository

Each stage below runs these steps for its repository and adds its own.

- **M1. Finish open work.** Merge or close every open pull request. List the open issues worth recreating.
- **M2. Compare.** Every branch and tag must have the same commit on Forgejo and GitHub.
- **M3. Export Claude's memories.** Memories are stored per repository address and do not follow the move. A session
  in the Forgejo checkout writes them all to a private file outside any repository, mode 600, and notes the count.
- **M4. Freeze Forgejo. Owner:** first remove the push mirror, then archive the repository on Forgejo. The mirror
  goes first because it would overwrite anything pushed to GitHub. Put the credential it used on the cleanup list.
- **M5. Configure GitHub. Owner:**
  - merging: squash only, auto-merge allowed, head branches deleted after merge;
  - Actions: the automatic token is read-only by default, and approval is required for all outside contributors;
  - give the agent's team write access, and install the Renovate app on the repository;
  - turn the repository on in Kritika (`https://kritika.greyrock.io`, account `github/greyrock-labs`, Repositories). Its App
    is already installed on all of them. On GitHub the bot is called with `@greyrock-kritika review`.

  Read the approval setting back:
  `gh api repos/greyrock-labs/<repo>/actions/permissions/fork-pr-contributor-approval` must say
  `all_external_contributors`.
- **M6. Repoint every checkout** to `https://github.com/greyrock-labs/<repo>.git`, and check it with `git remote -v`.
- **M7. First pull request on GitHub:** move `.forgejo/` to `.github/`, with workflows written for GitHub (below), and
  replace the repository's Forgejo links and instructions. All its checks must pass before it merges.
- **M8. Turn the ruleset on. Owner.** Then prove it: a direct push is refused, a pull request with a failing check
  cannot merge, and a passing one can.
- **M9. Import the memories.** A session in the GitHub checkout first looks at what its memory holds. If the old ones
  are there, skip the import. Otherwise save each one, rewriting those that describe Forgejo and leaving out those
  that no longer apply. Compare the count, then confirm that a cloud session sees them.
  This needs a session started after M6, so the stage hands it over: a short session of its own in the new checkout.
- **M10. Recreate the issues** from M1.

**Going back**, until Forgejo is removed: turn the ruleset and the apps off, unarchive the Forgejo repository, push
GitHub's `main` to it, restore the push mirror and point the checkouts back.

### How the workflows change

- One `ci.yaml` per repository, ending in `Build Success`. Permissions start at `contents: read`, and each job adds
  what it needs.
- Where a job is only needed for some files, a first job decides what changed and the others are skipped as a whole.
  They no longer start and then skip step by step.
- GitHub's cache replaces the build cache in Forgejo's registry. The workarounds for the runner's internal Forgejo
  address go.
- `github.` replaces `forgejo.`, and actions are named `owner/repo`, still pinned by commit.
- Cloud sessions can't use `gh pr`, so instructions for agents give the `gh api` form too.

## Stage 1: accounts and access

Done 2026-12-28.

- [x] **Owner:** create `greyrock-agent-smith`, with two-factor sign-in, and invite it to the organization as a member.
  - The account exists (`gh api user`, ID 374776082). Its token was issued for `greyrock-labs`. Two-factor sign-in is the
    owner's report; the token can't read it.
- [x] **Owner:** set the organization members' base permission to none.
  - The owner's report; the token can't read the setting. The account has read, and no write, on the four public
    repositories to be moved.
- [x] **Owner:** create a team `Agents` holding that account. It gets write access per repository in M5.
  - The owner's report; the token can't read teams. The first check of it is M5 of the trial.
- [x] **Owner:** create the agent's local token and store it with the command the agent provides.
  - Works, and its label, issuer, reader and expiry are in the path's metadata.
- [x] In `nix-config`: extend `claude-tank-setup` and `ssh-identity-guard.sh` so git and `gh` use
  `greyrock-agent-smith` for GitHub remotes and `tank` for Forgejo ones. The SSH rule stays as it is, and `tank_key`
  stays the login key for the hosts.
  - nix-config #271. `tgit` uses `greyrock-agent-smith` as soon as **any** remote of a checkout is on GitHub, so M6 replaces
    the Forgejo remote and never adds GitHub beside it. `tgh` is `gh` as that account; plain `gh` is blocked, reads too.
  - Commits carry the account's noreply address and are not signed: GitHub signs the squash merge.
  - Tested: `tgh api user` answers `greyrock-agent-smith`; plain git writes are refused for both forges
    (`scripts/test-identity-guard.sh`, 29 commands); the Forgejo pushes of this stage went out as `tank`. A dry-run push to
    GitHub was refused for `greyrock-agent-smith` by name, as it should be before M5.
- [x] Write the owner's standing rules that only existed in the global Claude settings into `home-ops` `AGENTS.md`, since
  cloud sessions load only what is in the repository. The other repositories get the same section in M7.
  - #2068, the sections on credentials and identity. The rules on live changes were already there.
- [x] **Owner:** update the Forgejo identity sections of the global Claude settings to cover both accounts.
  - Same file on both machines, compared by hash. It also lets the machines share the one GitHub token, as they share `tank`.

## Stage 2: Kritika on both forges

Done 2026-12-28. A review on GitHub is first seen in stage 3, when the first repository is turned on.

In `home-ops`, through Forgejo.

Kritika's configuration takes GitHub Apps and Forgejo connections side by side. `home-ops` needs its reviews on Forgejo
until stage 8, so if the two don't work together here, stop and rework this stage.

- [x] **Owner:** create the App `greyrock-kritika`, with webhook URL `https://kritika.greyrock.io/hooks/github`, and store
  its client ID, private key and webhook secret.
  - The stored key signs in as the App, with the guide's permissions (Contents: write, so it can resolve its own threads) and
    events. It is installed on **all repositories**, so M5 has no Kritika install. A repository is reviewed only
    once it is turned on in Kritika, and none of the GitHub ones is yet.
- [x] Add `config.apps.github` for the account `greyrock-labs`, and move the HTTPRoute from `envoy-internal` to
  `envoy-external`. Allow Forgejo's pod to reach `kritika.greyrock.io` through `envoy-external`
  (`dev/forgejo/app/ciliumnetworkpolicy-egress.yaml`, which today names only `auth.greyrock.io` there).
  - #2070. At startup Kritika registered the repositories of `github/greyrock-labs` and kept serving `home`, the Forgejo
    connection. For four minutes after the merge the cluster's DNS cache still gave Forgejo the old address.
- [x] Test from outside the house: the page loads, sign-in works, and the data endpoints answer 401 without it.
  - From the VPS `fluxer`: the page loads, the data endpoints and unsigned webhooks answer 401, and the metrics are not
    there. The owner signed in through Pocket ID, where nobody can sign up.
- [x] Test that a Forgejo pull request still gets its review, and that `@lab-assistant review` still starts one.
  - Both on #2071. One review in between failed because OpenAI's content filter refused the prompt; asking again worked.
- [x] Test that GitHub's webhooks arrive (added).
  - A push delivery, sent again by the owner, was answered 202 and handled on the `github` connection. For the first minutes
    after the merge GitHub failed to connect, most likely because it had looked the name up before it was public. Publish a
    name before anything on GitHub points at it.

## Stage 3: the trial, `renovate-config` and `esphome-config`

`renovate-config` goes first because every other repository's Renovate settings extend it.

- [ ] `renovate-config`: search its whole history for credentials, then publish it on GitHub. Run M1 to M10.
- [ ] In its `default.json`, add `rebaseWhen: "conflicted"`. `automergeType: "pr"`, `ignoreTests: false` and the branch
  prefix `renovate-` stay as they are. Update its README, which describes Forgejo's merges.
- [ ] **Owner:** install the Mend Renovate app with **Selected repositories**. Installed on all of them, it starts silent
  and opens no pull requests.
- [ ] `esphome-config`: run M1 to M10. Close the old Renovate dashboard issue; the app ignores what another account
  opened. M6 includes the checkout that Home Assistant's ESPHome uses.

The trial passes when all of these have been seen on `esphome-config`:

- [ ] A Renovate pull request opens, Kritika scores it, and it merges by itself.
- [ ] Kritika's threshold applies to `renovate[bot]`: its check for a Renovate pull request is the gating one.
- [ ] A local session opens and merges a pull request as `greyrock-agent-smith`, and `main` shows the commit as Verified.
- [ ] **Owner:** cloud sessions are turned on and connected as `greyrock-agent-smith`.
- [ ] A cloud session does the same. If it acts as the owner instead, stop: cloud sessions stay off until that is solved.
- [ ] A cloud session reads the repository's rules, and its memories after M9.

## Stage 4: `unleashed-voucher-manager`

- [ ] Decide the open release pull request first (M1). Releases are the owner's call.
- [ ] **Owner:** create the release App, and add the image signing key and its password to the Actions secrets again;
  Forgejo cannot show them. If they are no longer at hand, make a new pair and replace `cosign.pub`. Images signed
  before that verify only with the old one.
- [ ] Run M1 to M10. In M7:
  - `release-pr.sh`, `auto-release.sh` and `publish-release.sh` use GitHub's API and the release App;
  - images are pushed with the automatic token (`packages: write`) in place of the owner's token, after giving the
    repository write access to the existing package;
  - the second release on the GitHub mirror goes, since GitHub is now the only place;
  - `renovate-lock.yaml` commits as the release App, so CI runs on its commit, and `gitIgnoredAuthors` in
    `.renovaterc.json5` names that App;
  - Renovate's file patterns point at `.github/workflows/`;
  - both image jobs use the hosted runner in place of the `docker` label.
- [ ] Run the release workflow with `dry_run`: tests and both platforms build, nothing is published.
- [ ] Check the next real release: image, signature, tag and release notes.

## Stage 5: the Nix runner and the hosts

`nix-config` is still on Forgejo during this stage.

### The runner, in `home-ops`

- [ ] **Owner:** require approval for all outside contributors on GitHub's `nix-config`, and read it back as in M5. This
  comes **before** the runner is registered: a pull request from a fork can name any runner in its own workflow file.
- [ ] **Owner:** create the ARC App, install it on `nix-config` only, and store its IDs and key.
- [ ] Add `kubernetes/apps/actions-runner-system/actions-runner-controller/`, with `app/` for the controller and
  `runners/nix-config/` for the scale set:
  - scale set `nix-config-runner`, `githubConfigUrl: https://github.com/greyrock-labs/nix-config`, `minRunners: 0`,
    `maxRunners: 1`;
  - `containerMode` stays unset, because ARC's own Docker mode can't be changed. The pod template carries over
    `podspec-nix.yaml` from the Forgejo runner: the Docker sidecar with its cgroup setup, lock and limits, the
    `k8s-02` selector and toleration, and no service account token;
  - a new 120Gi `miroir-local` claim for `/var/lib/docker`. The old one stays with the old runner. Check that
    `k8s-02`'s pool has room for both;
  - a network policy like the Forgejo runner's, reduced to niks3, the NAS S3 endpoint and the internet.
- [ ] Add a `github` provider beside `forgejo` in niks3: issuer `https://token.actions.githubusercontent.com`, the same
  audience, scope and repository claims.
- [ ] Check the namespace's admission labels: the Docker sidecar is privileged.

### The hosts

- [ ] Merge a change of comin's `url` to GitHub
  (`nixos/modules/comin.nix`). The mirror has the same commits, so nothing else changes.
- [ ] Check that all eleven hosts now follow GitHub. A machine that was off picks the change up from Forgejo when it
  returns, because the frozen repository can still be read.

## Stage 6: `nix-config`

- [ ] Run M1 to M10.
- [ ] In M7: `flake-check.yaml` runs on `nix-config-runner` with `id-token: write` and keeps its one-at-a-time group;
  `ci-flake.sh` watches the new workflow path; the package-changes comment and the Claude Desktop update use GitHub's
  API, the update with its own App. The other jobs use hosted runners.

It passes when all of these have been seen:

- [ ] A pull request from an account outside the organization starts nothing until it is approved.
- [ ] A build pushes to niks3, and the log's claims line shows GitHub as the issuer.
- [ ] A second build reuses the store and is much faster than the first.
- [ ] The job cannot reach the Kubernetes API or other cluster services.
- [ ] A build over the memory limit ends its own pod and nothing else on `k8s-02`.
- [ ] A merge reaches a host through comin.
- [ ] The Mend app opens the weekly lock file maintenance pull request within its 30-minute limit. If it can't, add a
  scheduled workflow for that one job.

## Stage 7: `pocket-id-provision`

This repository decides who is in the admin groups, so a mistake here can lock people out.

- [ ] **Owner, before it is created on GitHub:** decide whether the Kritika App may reach it. The App is installed on all
  repositories, so its write access would cover this one too, even with reviews off. The alternative is **Only select
  repositories** on the App's installation, which then needs a click for each new repository.
- [ ] Create it on GitHub as **private**, before anything is pushed, and check that it is not publicly visible.
- [ ] **Owner:** add the read-only deploy key and store it.
- [ ] Run M1 to M10, without Kritika or Renovate, and without M8: a private repository can't have enforced rules on the
  Free plan. Until stage 9 nothing enforces the owner's approval, as on Forgejo today, so the agent asks for it on every
  pull request.
- [ ] In `home-ops`, point the `pocket-id-provision` GitRepository (`auth/pocket-id-operator/instance/`) at GitHub, with
  the new key and GitHub's host keys. Compare the commit before and after: it must be the same, so that Flux prunes no
  user or group.
- [ ] Sign in to one app as an admin and as a normal user.

## Stage 8: `home-ops`

Flux already reads `home-ops` from GitHub, and its webhook is already there, so deployment does not change.

- [ ] Run M1 to M10. In M7, `ci.yaml` has these jobs:
  - `actionlint`, `yamllint`, the OpenBao host policies and the DNS conflict check, as today;
  - `labeler`, skipped for pull requests from forks, whose token can't write labels;
  - the docs check, which also has to run when a description is edited, and still skips Renovate's branches;
  - `flate test`;
  - an image check: `flate diff images` against `main`, then `crane manifest` for each new image.
- [ ] Move the scripts to `.github/scripts/`, and update the hook path in `.claude/settings.json`. Teach
  `docs_check.py --hook` about `gh pr create` and creating a pull request with `gh api`; test that it blocks both, and
  that it lets reads through.
- [ ] Port `workaround_check.py` to GitHub's API.
- [ ] Update `AGENTS.md`, `docs/operations.md`, `docs/README.md`, `docs/apps.md`, `docs/platform.md`, the skills and
  `.agents/instructions/`. Replace what they say about konflate.
- [ ] Close the open Renovate pull requests and the old dashboard. Check that the high-risk list in
  `.renovate/autoMerge.json5` still holds: one of those updates must stay open with a score of 5.
- [ ] Merge a harmless change and check that Flux applies that commit.

## Stage 9: settle, then clean up

- [ ] Use GitHub for everything. Forgejo, its runner, the Renovate operator and konflate keep running, unused.
- [ ] **Owner:** say when the move is settled.
- [ ] **Owner:** move the organization to the Team plan. Then run M8 on `pocket-id-provision`, with 1 required approval.
- [ ] **Owner:** decide what happens to Hermes, which still signs in to Forgejo.
- [ ] Work through the [cleanup list](cleanup.md).

## Not verified yet

Each has a check in the stage named. None of them has been tried.

| Assumption | Checked in |
| --- | --- |
| Kritika reviews a GitHub pull request; its App connection and webhooks work beside Forgejo's | Stage 3 |
| Cloud sessions can act as `greyrock-agent-smith` | Stage 3 |
| Memories need to be copied; two addresses of `home-ops` were seen to have separate ones | Stage 3, M9 |
| ARC works with the persistent Docker directory and the custom sidecar | Stage 6 |
| niks3 accepts GitHub's tokens beside Forgejo's | Stage 6 |
| The Mend app can do the weekly Nix lock file maintenance | Stage 6 |
