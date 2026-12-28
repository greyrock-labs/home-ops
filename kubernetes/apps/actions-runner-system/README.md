# GitHub Actions runner for nix-config

GitHub's hosted runners are too small for cold Nix builds, so `greyrock-labs/nix-config` has a runner here, run by
[actions-runner-controller](https://github.com/actions/actions-runner-controller) (ARC). Every other repository uses the
hosted ones. A job gets it with `runs-on: nix-config-runner`.

- `actions-runner-controller/app/` is the controller. It watches this namespace only.
- `actions-runner-controller/runners/nix-config/` is the scale set: no pod while idle, one at a time, each for one job. The
  small listener pod beside the controller asks GitHub for work, so nothing connects in from the internet.

Both charts must have the same version. Keep the runner image current: GitHub stops giving jobs to old runner versions.

## Who can use it

A pull request can name any runner in its own workflow file, and a job here controls a privileged Docker daemon. So on
GitHub, `nix-config` must keep the setting that workflows wait for approval for **all** outside contributors, and an
outside pull request is approved only after reading its workflow changes. As the owner:

```sh
gh api repos/greyrock-labs/nix-config/actions/permissions/fork-pr-contributor-approval --jq .approval_policy
```

must answer `all_external_contributors`.

## The runner pod

- **Docker** runs in a privileged sidecar, so the namespace has `pss.policy.greyrock.io/baseline: audit`. `containerMode` is
  unset because ARC's own Docker mode can't be changed. The runner reaches the daemon over a shared socket; there is no
  TCP port.
- **Limits:** the sidecar has 12 CPUs and 40Gi. It starts dockerd with `--cgroup-parent` set to its own cgroup, so the
  build's containers count towards them. By default they would land beside the pod and escape every limit.
- **Storage:** `/var/lib/docker` is the claim `nix-config-runner-docker` (120Gi, on `k8s-02`), which keeps the Nix image, the
  Nix store and Nix's git cache between jobs. It is disposable: deleting it costs one cold build. A lock in it makes a second
  sidecar wait up to 10 minutes for the first, so two daemons never share it.
- **Node:** `k8s-02`, the CI worker.
- **Access:** no service account token. The network policy allows DNS, niks3 (`niks3.dev.svc.cluster.local`), the NAS S3
  endpoint niks3 hands out upload addresses for, and the internet on 80 and 443. The label
  `egress.policy.home.arpa/block-all` keeps the cluster's broad default policy away from the pod.

Jobs push to niks3 with a short-lived GitHub Actions token (its `github` provider), so no stored credential is involved.

## Credential

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| `greyrock-arc-nix-config` | GitHub App of the organization `greyrock-labs` (Settings, Developer settings, GitHub Apps), installed on `nix-config` only | `kv/cluster/github-arc-nix-config` (`app_id`, `installation_id`, `private_key`) | the controller and the listener, to register runners |

Its permissions are administration: write and metadata: read, which registering on one repository needs. Job pods never see the key.
