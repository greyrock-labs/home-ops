# Moving from Forgejo to GitHub

Every repository in `greyrock-labs` moves from Forgejo (`git.greyrock.io`) to
[github.com/greyrock-labs](https://github.com/greyrock-labs). What is left behind is collected in the
[cleanup list](cleanup.md), and each item on it is removed only with the owner's go.

**Why:** the Forgejo runners are not worth keeping, and Claude Code's cloud sessions need repositories on GitHub.

**Status:** every repository is on GitHub, and the owner said on 2026-12-28 that the move is settled. Stages 1 to 8 are done except for one check in
stage 4: the next real release of `unleashed-voucher-manager`, which had not happened by 2026-12-29. Stage 9 is in progress: only the last item
on the [cleanup list](cleanup.md), deleting these files, is open.
**Next step:** once `unleashed-voucher-manager` has released a version after v1.0.8, check it (stage 4), then do the last item on the cleanup list.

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
| Hermes | Not migrated. It is removed completely (decided in stage 9) |
| History | Git history is already on GitHub. Pull requests and issues are not imported; they stay in Forgejo's last backup |

### Rules on `main`

These match Forgejo today unless noted.

| Repository | Required checks |
| --- | --- |
| `esphome-config`, `unleashed-voucher-manager` | `Kritika / Review`, `Build Success` |
| `home-ops` | `Kritika / Review`, `Build Success`, `Docs updated` |
| `renovate-config` | `Kritika / Review` |
| `nix-config` | `Build Success`, `Docs updated`. Kritika reviews but is not required |
| `pocket-id-provision` | None, but a pull request with the owner's approval is required (new; on since stage 9) |

One ruleset named `Main` on each default branch:

- a pull request is required, with 0 approvals (1 on `pocket-id-provision`);
- squash is the only merge method (Forgejo allows all of them, with squash as the default);
- force pushes and deletion are blocked;
- branches do not have to be up to date before merging, or every merge would restart the checks of all the others;
- the bypass list holds only the repository admin role, for pull requests only. That keeps the owner's per-PR override.

`Build Success` is the last job of each CI workflow. It fails when any job before it failed or was cancelled, and
passes when they passed or were skipped. The docs check becomes a required check this way, which it is not today. In
`nix-config` it is a workflow and a required check of its own: it also runs when a description is edited, and inside
`ci.yaml` that would build every host again. `home-ops` does the same, or an edited description would render the whole cluster again.

### Credentials

Every consumer gets its own, recorded as [AGENTS.md](../../AGENTS.md) and the owner's rules require: label, issuer,
where it is stored, who uses it.

| Credential | Permissions | Stored at |
| --- | --- | --- |
| Agent token, local sessions | Contents, pull requests, issues and workflows: write. Actions and commit statuses: read. All repositories, so the team decides where it can write | `kv/workstation/github-agent-smith` |
| Agent login, cloud sessions | A separate GitHub CLI login of the same account, with the scopes `repo`, `read:org`, `gist` and `workflow`, without expiry. Revoked in that account under **Settings > Applications > Authorized OAuth Apps**, entry GitHub CLI | The owner's Claude account, sent there by `/web-setup` |
| Kritika App | As its [setup guide](https://kritika.home-operations.com/setup/) lists | `kv/cluster/github-kritika` |
| ARC App, installed on `nix-config` only | Administration: write, metadata: read (what ARC needs to register on one repository) | `kv/cluster/github-arc-nix-config` |
| Release App `greyrock-release`, on `unleashed-voucher-manager` only | Contents, pull requests: write | There: Actions secret `RELEASE_APP_PRIVATE_KEY`, variable `RELEASE_APP_CLIENT_ID` |
| CI commit App `greyrock-nix-config-ci`, on `nix-config` only | Contents: write | There: Actions secret `COMMIT_APP_PRIVATE_KEY`, variable `COMMIT_APP_CLIENT_ID` |
| Flux deploy key for `pocket-id-provision` | Read-only | `kv/cluster/github-pocket-id-provision-flux` |

The agent token is named `claude-code-local` and expires 2027-12-28; the organization allows at most 365 days. GitHub's
documentation lists no checks permission for this kind of token. It reads check results on public repositories without one
(tested). On the private `pocket-id-provision` it can't (403), while commit statuses can be read; there are no checks there.

App names are unique across GitHub, so each gets a `greyrock-` prefix. The two CI Apps exist because a pull request
opened, or a commit pushed, with a workflow's automatic token does not start CI by itself.

## Moving a repository

Each stage below runs these steps for its repository and adds its own.

- **M1. Finish open work.** Merge or close every open pull request. List the open issues worth recreating.
- **M2. Compare.** Every branch and tag must have the same commit on Forgejo and GitHub.
- **M3. Export Claude's memories.** Memories are stored per repository address and do not follow the move. A session
  in the Forgejo checkout writes them all to a private file outside any repository, mode 600, and notes the count.
- **M4. Freeze Forgejo. Owner:** first remove the push mirror, then archive the repository on Forgejo. The mirror
  goes first because it would overwrite anything pushed to GitHub. Then delete the deploy key the mirror signed in with,
  on GitHub under the repository's **Settings > Deploy keys**. This is the one credential that does not wait for the
  cleanup.
- **M5. Configure GitHub. Owner.** The first three are `docs/github-migration/configure.sh settings <repo>`, which also
  reads them back:
  - merging: squash only, auto-merge allowed, head branches deleted after merge;
  - Actions: the automatic token is read-only by default, and approval is required for all outside contributors;
  - give the agent's team write access;
  - add the repository to the Renovate app, after M8: without required checks nothing holds an update back;
  - turn the repository on in Kritika (`https://kritika.greyrock.io`, account `github/greyrock-labs`, Repositories). Its App
    is installed on selected repositories since stage 7: the five that are not `pocket-id-provision`. A new repository has to be
    added there first. On GitHub the bot is called with `@greyrock-kritika review`. Turn it on before the
    first pull request opens: it skips one opened earlier, comments included, until that is closed and reopened.

  Only the owner's login can read the approval setting back (the agent's token gets 403). It must say
  `all_external_contributors`.
- **M6. Repoint every checkout** to `https://github.com/greyrock-labs/<repo>.git`, and check it with `git remote -v`.
  First look in each one for commits and changes that were never pushed. `git remote -v` shows an SSH push address because of
  a rule in the owner's git config; `tgit` ignores it and pushes over HTTPS.
- **M7. First pull request on GitHub:** move `.forgejo/` to `.github/`, with workflows written for GitHub (below), and
  replace the repository's Forgejo links and instructions. Its `AGENTS.md` gets the credential and identity rules, as in
  `esphome-config`. All its checks must pass before it merges.
- **M8. Turn the ruleset on. Owner:** `docs/github-migration/configure.sh ruleset <repo> <approvals> [required check...]`.
  It ties each check to the App that reports it. Then prove it: a direct push is refused, a pull request with a failing
  check cannot merge, and a passing one can. It can go on while the M7 pull request is open, and then guards that one too.
- **M9. Copy the memories to the cloud.** The local checkout keeps its memories after M6 (seen on `esphome-config`). Check
  that with the count from M3, in a session started after M6. Cloud sessions have a folder of their own, which starts
  empty. If the repository has memories, a cloud session with the repository selected saves them there from the export,
  which the owner attaches: it rewrites those that describe Forgejo and leaves out those that no longer apply. The two
  folders do not follow each other afterwards. This needs a session of its own, so the stage hands it over.
- **M10. Recreate the issues** from M1.

**Going back**, until Forgejo is removed: turn the ruleset and the apps off, unarchive the Forgejo repository, push
GitHub's `main` to it, restore the push mirror with a new deploy key and point the checkouts back.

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

- [x] `renovate-config`: search its whole history for credentials, then publish it on GitHub. Run M1 to M10.
  - No credentials in any version, commit message or old pull request branch. It was already public on the owner's personal
    account, with the same commit, and was transferred from there. The repositories on Forgejo read the presets from
    Forgejo's archived copy; the next hourly run finished without problems.
  - No memories (M3) and no issues (M10) to carry over.
- [x] In its `default.json`, add `rebaseWhen: "conflicted"`. `automergeType: "pr"`, `ignoreTests: false` and the branch
  prefix `renovate-` stay as they are. Update its README, which describes Forgejo's merges.
  - renovate-config #1 on GitHub.
- [x] **Owner:** install the Mend Renovate app with **Selected repositories**. Installed on all of them, it starts silent
  and opens no pull requests.
  - In Mend's own setup: **Renovate Only**, then **Scan and Alert**. The default, Scan Only, is the silent mode. Each later
    repository is added to the same installation.
- [x] `esphome-config`: run M1 to M10. Close the old Renovate dashboard issue; the app ignores what another account
  opened. M6 includes the checkout that Home Assistant's ESPHome uses.
  - No memories and no issues to carry over. Home Assistant's checkout held one edit that had never been pushed; it is on
    `main` now (esphome-config #3), and the checkout matches it. Look for unpushed commits in every checkout during M6.
  - The old lint job could not have passed, because yamllint's own config was broken. Run each check on all files in M7.

The trial passes when all of these have been seen on `esphome-config`:

- [x] A Renovate pull request opens, Kritika scores it, and it merges by itself.
  - esphome-config #6. The first review scored it 4 because it had read no upstream source; a second one, asked for in a
    comment with the link to the changes, gave 5, and `renovate[bot]` merged it.
- [x] Kritika's threshold applies to `renovate[bot]`: its check for a Renovate pull request is the gating one.
  - The 4/5 on #6 failed the check and held the merge back, while #1 merged with a 4/5 as `greyrock-agent-smith`'s.
- [x] A local session opens and merges a pull request as `greyrock-agent-smith`, and `main` shows the commit as Verified.
  - esphome-config #1, #3 and #4. `Agents` gives write access, and direct pushes and a failing check are refused.
- [x] **Owner:** cloud sessions are turned on and connected as `greyrock-agent-smith`.
  - `/web-setup` takes whatever login `gh` has, so it ran with a temporary `GH_CONFIG_DIR` holding only the agent's login,
    deleted afterwards. `gh auth login` needs `--no-expiring` for this, and `--insecure-storage` keeps it out of the
    owner's keyring.
  - The Claude GitHub App is not installed, and is not needed for sessions started at `claude.ai/code`. The desktop app and
    `claude --cloud` insist on it, so cloud sessions are started on the website.
- [x] A cloud session does the same. If it acts as the owner instead, stop: cloud sessions stay off until that is solved.
  - esphome-config #7: pushed, opened and merged as `greyrock-agent-smith`; `main` shows it as Verified.
- [x] A cloud session reads the repository's rules, and its memories after M9.
  - The rules are there from the start when the repository is chosen before the first message, and not otherwise.
  - The memories are **not shared**: the cloud session has its own folder, while the local checkout kept its old one after
    M6. Both are empty here, so nothing was lost. M9 is changed to match.

## Stage 4: `unleashed-voucher-manager`

- [x] Decide the open release pull request first (M1). Releases are the owner's call.
  - Released: v1.0.8, the last one from Forgejo. Image, signature, tag and release notes checked.
- [x] **Owner:** create the release App, and add the image signing key and its password to the Actions secrets again;
  Forgejo cannot show them. If they are no longer at hand, make a new pair and replace `cosign.pub`. Images signed
  before that verify only with the old one.
  - The App is `greyrock-release`. The owner still had the key, and it matches `cosign.pub`, so nothing changes for old images.
- [x] Run M1 to M10. In M7:
  - `release-pr.sh`, `auto-release.sh` and `publish-release.sh` use GitHub's API and the release App;
  - images are pushed with the automatic token (`packages: write`) in place of the owner's token, after giving the
    repository write access to the existing package;
  - the second release on the GitHub mirror goes, since GitHub is now the only place;
  - `renovate-lock.yaml` commits as the release App, so CI runs on its commit, and `gitIgnoredAuthors` in
    `.renovaterc.json5` names that App;
  - Renovate's file patterns point at `.github/workflows/`;
  - both image jobs use the hosted runner in place of the `docker` label.
  - unleashed-voucher-manager #1 on GitHub. The ruleset refuses a direct push, and a merge while a check is missing or failing. No issues to
    carry over. The one checkout is on the workstation; todds-desktop has none of the three repositories moved so far.
  - `auto-release.sh` reads GitHub's merge state in place of the commit statuses, so the ruleset decides what counts as green.
- [x] M9: copy the memories to the cloud. There are 6, and the local checkout still has all of them after M6. The export is on
  the workstation, outside any repository.
  - A cloud session read the attached export and reported all 6 saved: 2 word for word, 2 shortened by what `AGENTS.md` already
    says, 2 rewritten for GitHub.
  - Cloud sessions can't be given `home-ops` yet, so until stage 8 they can't follow a memory that points at its instructions.
- [x] Run the release workflow with `dry_run`: tests and both platforms build, nothing is published.
  - Passed in 11 minutes with nothing cached. Login, signing and publishing were skipped, and `latest` did not move.
- [ ] Check the next real release: image, signature, tag and release notes. It is also the first use of the package's write
  access and of the App's pull request, merge and tag.
- [x] Check Renovate's first update: Kritika scores it, and it merges by itself. Nothing was out of date on the day of the move.
  - unleashed-voucher-manager #5 on 2026-12-29: Kritika gave it 5/5, and `renovate[bot]` merged it once `Build Success` passed.
  - A `.kritika.yaml` is not needed. Kritika works from the release notes in Renovate's pull request; it gave ten earlier updates
    here a 5 that way, and the hosted app supplies the same notes. The 4 in stage 3 was a one-off.

## Stage 5: the Nix runner and the hosts

`nix-config` is still on Forgejo during this stage.

### The runner, in `home-ops`

- [x] **Owner:** require approval for all outside contributors on GitHub's `nix-config`, and read it back as in M5. This
  comes **before** the runner is registered: a pull request from a fork can name any runner in its own workflow file.
  - Read back as `all_external_contributors` before anything was registered.
- [x] **Owner:** create the ARC App, install it on `nix-config` only, and store its IDs and key.
  - The App is `greyrock-arc-nix-config`. The stored key signs in as it, with administration: write and metadata: read, and
    reaches `nix-config` only.
- [x] Add `kubernetes/apps/actions-runner-system/actions-runner-controller/`, with `app/` for the controller and
  `runners/nix-config/` for the scale set:
  - scale set `nix-config-runner`, `githubConfigUrl: https://github.com/greyrock-labs/nix-config`, `minRunners: 0`,
    `maxRunners: 1`;
  - `containerMode` stays unset, because ARC's own Docker mode can't be changed. The pod template carries over
    `podspec-nix.yaml` from the Forgejo runner: the Docker sidecar with its cgroup setup, lock and limits, the
    `k8s-02` selector and toleration, and no service account token;
  - a new 120Gi `miroir-local` claim for `/var/lib/docker`. The old one stays with the old runner. Check that
    `k8s-02`'s pool has room for both;
  - a network policy like the Forgejo runner's, reduced to niks3, the NAS S3 endpoint and the internet.
  - #2077. The scale set is registered and its listener is connected to GitHub. The API server accepts the runner's pod (dry run).
    The [README](../../kubernetes/apps/actions-runner-system/README.md) describes it.
  - `k8s-02`'s pool is 637 GB, with 124 GB in use. The claim stays `Pending` until the first job.
  - Docker is reached over a shared socket in place of TLS on a TCP port, because GitHub's runner image does not run as root.
- [x] Add a `github` provider beside `forgejo` in niks3: issuer `https://token.actions.githubusercontent.com`, the same
  audience, scope and repository claims.
  - niks3 loaded both providers at its start. A token from GitHub is first tried in stage 6.
- [x] Check the namespace's admission labels: the Docker sidecar is privileged.
  - `baseline` is audited and not enforced, as in `forgejo-runner`.

### The hosts

- [x] Merge a change of comin's `url` to GitHub
  (`nixos/modules/comin.nix`). The mirror has the same commits, so nothing else changes.
  - nix-config #272.
- [x] Check that all hosts now follow GitHub. A machine that was off picks the change up from Forgejo when it
  returns, because the frozen repository can still be read.
  - All ten deployed it; the eleventh, `andys-desktop`, is not installed yet. The owner had the
    waiting hosts switch at once (`comin confirmation accept`).
  - Watch a deployment in Prometheus (`comin_deployment_info`), not over SSH: a session that closed during the switch made it fail on `resolver-02`
    (the user's services were being reloaded). `comin deployment submit-latest` deployed it again.

## Stage 6: `nix-config`

- [x] Run M1 to M10.
  - M1: the owner closed Forgejo's #270 (lock file maintenance) and #153 (Fluxer, still held for the owner). Renovate opened
    both again on GitHub. M10: no issues to carry over.
  - M2 to M6: `main` was the same commit on both, without tags. 33 memories exported. The checkouts on the workstation and
    todds-desktop had nothing unpushed.
  - M7: nix-config #1 on GitHub. M8: the ruleset refuses a direct push of a commit without a pull request, and a merge while a check is
    missing or failing.
  - A push to `main` of a pull request's own head commit is **accepted** once its checks have passed, and GitHub marks the pull
    request as merged. #1 went in that way, by a push meant to be refused. Its checks had passed and it was one commit, so
    the result is what a squash would have given. Test a refusal with a commit that has no pull request.
  - M9: a cloud session reported all 33 saved: 24 unchanged, 9 rewritten or shortened. A session in the local
    checkout after M6 still counted 33.
- [x] In M7: `flake-check.yaml` runs on `nix-config-runner` with `id-token: write` and keeps its one-at-a-time group;
  `ci-flake.sh` watches the new workflow path; the package-changes comment uses GitHub's API. The other jobs use hosted runners.
  - It is a job of `ci.yaml`. The group has `queue: max`: by default GitHub keeps one waiting run and cancels the others.
- [x] **Owner:** create the CI commit App. The steps that fill in package hashes and DNS records push to the pull request's branch,
  today with two Forgejo tokens (`PACKAGE_HASHES_TOKEN`, `DNS_RECORDS_TOKEN`). `gitIgnoredAuthors` in `.renovaterc.json5` then
  names the App. The Claude Desktop update this plan had here is gone: Renovate does it since nix-config #227.
  - In a test pull request the App committed a DNS record, and the checks started on its commit.
- [x] Don't let Forgejo's and GitHub's Nix jobs run at the same time: each may use 40Gi, and `k8s-02` has 64 GiB.
  - Forgejo's repository is archived, so it starts none.

It passes when all of these have been seen:

- [x] A pull request from an account outside the organization starts nothing until it is approved.
  - nix-config #7, from a fork of a new account: both workflows stopped at `action_required` with no jobs, and no runner started.
  - Don't add a `pull_request_target` workflow: GitHub runs those without the approval.
- [x] A build pushes to niks3, and the log's claims line shows GitHub as the issuer.
  - niks3 accepted the token. The lock file build (nix-config #6) uploaded what was new.
- [x] A second build reuses the store and is much faster than the first.
  - 17m54s with an empty store, then 1m15s.
- [x] The job cannot reach the Kubernetes API or other cluster services.
  - Tried from the job and from a build container: the Kubernetes API, the kubelet, Talos, Forgejo, Kritika, the router and the NAS are blocked;
    niks3, the NAS's S3 and GitHub answer.
  - `https://bao.greyrock.io` answers too, because it shares its address and port with S3. It still needs a login, and the Forgejo runner had the same
    opening.
- [x] A build over the memory limit ends its own pod and nothing else on `k8s-02`.
  - The kernel stopped it after 17 seconds, and Docker with it. Nothing else on the node restarted, and the job failed.
- [x] A merge reaches a host through comin.
  - nix-config #6 is on all ten hosts. The owner had the waiting ones switch at once.
- [x] The Mend app opens the weekly lock file maintenance pull request within its 30-minute limit. If it can't, add a
  scheduled workflow for that one job.
  - It opened nix-config #6 90 seconds after it was asked for on the dashboard. Its build took 14m22s, and the package changes of
    every host were posted. No scheduled workflow is needed.

## Stage 7: `pocket-id-provision`

This repository decides who is in the admin groups, so a mistake here can lock people out.

- [x] **Owner, before it is created on GitHub:** decide whether the Kritika App may reach it. The App is installed on all
  repositories, so its write access would cover this one too, even with reviews off. The alternative is **Only select
  repositories** on the App's installation, which then needs a click for each new repository.
  - It may not. The App is now installed on five selected repositories; its own list of them does not hold this one.
- [x] Create it on GitHub as **private**, before anything is pushed, and check that it is not publicly visible.
  - GitHub answers 404 without a login, for the page, the API and the download, also after the push.
- [x] **Owner:** add the read-only deploy key and store it.
  - `flux-pocket-id-provision`. The agent made and stored the key, and the owner added its public half.
- [x] Run M1 to M10, without Kritika or Renovate, and without M8: a private repository can't have enforced rules on the
  Free plan. Until stage 9 nothing enforces the owner's approval, as on Forgejo today, so the agent asks for it on every
  pull request.
  - Nothing was open, there were no memories or issues to carry over, and it never had a push mirror. `main` is the same
    commit on both. Its first pull request added a README and `AGENTS.md`, which has the rule to ask the owner before every merge.
  - The setting for outside contributors' workflows was not made: it is for public repositories, and this one has no workflows.
  - The owner deleted Forgejo's webhook and added one on GitHub with the same token, so the token still has one sender.
    Going back needs that webhook on Forgejo again.
- [x] In `home-ops`, point the `pocket-id-provision` GitRepository (`auth/pocket-id-operator/instance/`) at GitHub, with
  the new key and GitHub's host keys. Compare the commit before and after: it must be the same, so that Flux prunes no
  user or group.
  - #2082. The same commit before and after, and every user and group kept its ID. The next merge on GitHub reached Flux
    through the webhook in 6 seconds.
- [x] Sign in to one app as an admin and as a normal user.
  - The owner's report: still an admin in Grafana, and a normal user's sign-in works.

## Stage 8: `home-ops`

Flux already reads `home-ops` from GitHub, and its webhook is already there, so deployment does not change.

- [x] Run M1 to M10. In M7, `ci.yaml` has these jobs:
  - `actionlint`, `yamllint`, the OpenBao host policies and the DNS conflict check, as today;
  - `labeler`, skipped for pull requests from forks, whose token can't write labels;
  - the docs check, which also has to run when a description is edited, and still skips Renovate's branches;
  - `flate test`;
  - an image check: `flate diff images` against `main`, then `crane manifest` for each new image.
  - M1: two Renovate pull requests (kopiur and miroir, both high-risk) were closed for the app to open again. Of the issues, one was
    done as home-ops #3 on GitHub (the descheduler's extra permissions) and one goes with the Renovate operator. M10: nothing left to recreate.
  - M2 to M6: `main` was the same commit on both, without tags. 137 memories exported. Flux applied that commit before and after the freeze. The
    workstation and todds-desktop had nothing unpushed. The workstation's checkout had a push address of its own (`remote.origin.pushurl`)
    that `git remote set-url` leaves alone; it is gone.
  - M7: home-ops #1. The docs check is a workflow of its own. yamllint runs on all files now, which needed two lines fixed.
    `flate` takes 14 seconds in CI and the images 11, both skipped when nothing under `kubernetes/` changed.
  - M8: the ruleset refuses a direct push, and a merge while checks are missing or failing (#2, closed).
  - M9: a cloud session went through all 137 in the export: 56 saved unchanged, 35 rewritten, 46 left out, none refused. The cloud's memory was
    empty before and lists 91 now.
- [x] Count the memories of the local checkout, in the next local session in `~/src/greyrock-labs/home-ops`. There were 137 at the export.
  - Still 137, on 2026-12-28.
- [x] Move the scripts to `.github/scripts/`, and update the hook path in `.claude/settings.json`. Teach
  `docs_check.py --hook` about `gh pr create` and creating a pull request with `gh api`; test that it blocks both, and
  that it lets reads through.
  - Tested with 17 commands, `tgit` and `tgh` included.
- [x] Port `workaround_check.py` to GitHub's API.
  - A run on GitHub passed. No workaround comment is left in the repository, so it has not opened an issue there yet.
- [x] Update `AGENTS.md`, `docs/operations.md`, `docs/README.md`, `docs/apps.md`, `docs/platform.md`, the skills and
  `.agents/instructions/`. Replace what they say about konflate.
  - Also `docs/overview.md` and the OpenSpec baseline, which called Forgejo the authoritative repository.
- [x] Close the open Renovate pull requests and the old dashboard. Check that the high-risk list in
  `.renovate/autoMerge.json5` still holds: one of those updates must stay open with a score of 5.
  - The app opened kopiur (#4) and miroir (#5) again. Both have a 5, passing checks and automerge off, and stay open for the owner. A
    `mise-action` update opened with them (#6) also got a 5, and `renovate[bot]` merged it.
- [x] Merge a harmless change and check that Flux applies that commit.
  - #1 and #3: every Kustomization was on the merged commit within a minute, and none failed.

## Stage 9: settle, then clean up

- [x] Use GitHub for everything.
  - In the hour before Forgejo's removal only the owner's browser, the agent's `fjo` and apps removed that day called it.
- [x] **Owner:** say when the move is settled.
  - Said on 2026-12-28.
- [x] **Owner:** move the organization to the Team plan. Then run M8 on `pocket-id-provision`, with 1 required approval,
  and change its `AGENTS.md`, which says that GitHub does not enforce the approval.
  - Done on 2026-12-28. The ruleset refused the agent's direct push, and a merge without approval; its #2, which changed `AGENTS.md`, merged
    once the owner had approved it.
- [x] **Owner:** decide what happens to Hermes, which still signs in to Forgejo.
  - Decided on 2026-12-28: it is removed completely. What goes is on the [cleanup list](cleanup.md).
- [ ] Work through the [cleanup list](cleanup.md).

## Later

Asked for by the owner during the move, and not part of a stage. Each is a task of its own.

- [x] Kritika: look at how [onedr0p/home-ops](https://github.com/onedr0p/home-ops) sets up its AI reviewers, compare it with
  ours, and decide with the owner whether to change to it. Until then ours ran on one ChatGPT login through
  CLIProxyAPI, and on 2026-12-28 a review stood still for five minutes on one unanswered model call.
  - Done on 2026-12-28. Kritika signs in to ChatGPT itself and falls back to OpenRouter (`docs/apps.md`). Nothing else used CLIProxyAPI,
    so it was removed.
- [ ] `unleashed-voucher-manager`: `release.yaml` repeats the `test` job of `ci.yaml`, and every job repeats its checkout and
  tool setup. Share them through a reusable workflow.
