# openbao-kv-purge

A daily CronJob (04:41) that hard-deletes OpenBao KV v2 paths that were soft-deleted more than
30 days ago. Agents and the owner retire a secret with a soft delete (`bao kv delete`,
undoable with `bao kv undelete`); this job removes it for good once the 30 days are up, so no
one has to run `bao kv metadata delete` by hand.

## What it deletes

A path under `kv/` qualifies when its **current** version has a `deletion_time` older than
`RETENTION_DAYS` (30) and is not destroyed. The job then deletes the path's metadata, which
removes every version and the path itself. A path whose current version is live is never
touched, whatever the state of its older versions. An undelete within the 30 days stops the
purge.

It reads only metadata (`kv/metadata/`), never a secret value, and prints each purged path
with its deletion time. A folder it cannot list or a path it cannot delete is reported and
the job exits non-zero.

## Access

- Kubernetes auth, role `openbao-kv-purge` (service account `openbao-kv-purge` in
  `security`), policy `kv-purge`: read, list and delete on `kv/metadata/*`
  (`scripts/openbao/roles/kubernetes/openbao-kv-purge.json`,
  `scripts/openbao/policies/kv-purge.hcl`). Token TTL 15 minutes, revoked at the end of the run.
- OpenBao reviews the pod's own projected token, so the service account has
  `system:auth-delegator` (`app/clusterrolebinding.yaml`).
- Egress is blocked except to the NAS OpenBao (`10.1.25.21:443`) and DNS.
- The policy cannot tell a soft-deleted path from a live one: the token could delete any
  path's metadata. The nightly Raft snapshots (`scripts/openbao/README.md`, "Backups") are the
  way back.

The role and policy are applied by the owner with `scripts/openbao/apply.py policies` and
`scripts/openbao/apply.py roles`.

## Alerts

- `KubeJobFailed` (kube-prometheus-stack default, warning, 15m): a run failed. The failed Job
  is kept for a day, so the alert stays up until it is removed or fixed.
- `OpenBaoKvPurgeMissing` (`app/prometheusrule.yaml`, warning, 30m): no successful run in 26
  hours, which also covers a CronJob that never starts (suspended, missed start, deleted).

Both go to Pushover ([alerting](../../../../docs/monitoring/alerting.md)). The job's log
says which path or folder failed: `kubectl -n security logs job/<job>`.

## Checking it

A one-off run from the CronJob, with extra settings: `DRY_RUN=true` lists what would go without
deleting; `KV_PREFIX=test/` (ending in `/`) walks one folder only; `RETENTION_DAYS` may be
fractional (`0.001` is about 90 seconds). Always pair a short retention with a `KV_PREFIX`,
or real soft-deleted paths go early.

```sh
kubectl -n security create job --from=cronjob/openbao-kv-purge openbao-kv-purge-test \
  --dry-run=client -o yaml |
  yq '(.spec.template.spec.containers[0].env[] | select(.name == "RETENTION_DAYS")).value = "0.001" |
    .spec.template.spec.containers[0].env += [
      {"name": "DRY_RUN", "value": "true"},
      {"name": "KV_PREFIX", "value": "test/"}]' |
  kubectl create -f -
kubectl -n security logs -f job/openbao-kv-purge-test
kubectl -n security delete job openbao-kv-purge-test --wait
```

Set `RETENTION_DAYS` in place: appending a second entry makes the result depend on which one
wins. Use `create`, not `apply`, and delete the job before the next run: a Job's pod template
cannot be changed.
