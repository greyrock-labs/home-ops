# Restoring from the Cloudflare R2 offsite copy

Use this when TrueNAS (`nas`) and its S3 data are gone, with or without the
cluster. If only the cluster is lost and TrueNAS S3 is intact, skip to
[Bootstrap the cluster](#3-bootstrap-the-cluster).

## What is where

Everything that matters is backed up to TrueNAS S3 (`https://s3.greyrock.io`,
Traefik on `nas` → `10.1.20.12:9000`) and mirrored nightly to R2:

| TrueNAS bucket | R2 bucket                 | Contents                                                      | Mirrored by                                             |
| -------------- | ------------------------- | ------------------------------------------------------------- | ------------------------------------------------------- |
| `kopiur`       | `home-ops-kopiur-backups` | Kopia repository with every app PVC (`ClusterRepository/nas`) | `RepositoryReplication/r2`, 05:00 America/New_York      |
| `cnpg`         | `home-ops-cnpg-backups`   | CloudNativePG base backups + WAL, one prefix per cluster      | `CronJob/offsite-sync` (rclone), 04:00 America/New_York |
| `kanidm`       | `home-ops-kanidm-backups` | Encrypted Kanidm backups (`sso/`)                             | `CronJob/offsite-sync` (rclone), 04:00 America/New_York |

Both mirrors live in `system`: `kubernetes/apps/system/kopiur/repository/` and
`kubernetes/apps/system/offsite-sync/`. The R2 copy can lag TrueNAS by up to a
day.

Not backed up anywhere: `kritika-postgres` (deliberately), and the regenerable
cache volumes (`plex-cache`, `jellyfin-metadata`, `radarr-cache`,
`sabnzbd-cache`), which rebuild themselves. `jellyfin-metadata` holds only
extracted subtitles; Jellyfin's images are on the backed-up `jellyfin` volume.

### Secrets you need (OpenBao on the NAS)

| Path (`kv/`)                    | Keys                                             | Used for                        |
| ------------------------------- | ------------------------------------------------ | ------------------------------- |
| `cluster/cloudflare-r2-backups` | `access_key_id`, `secret_access_key`, `endpoint` | Reading the R2 buckets          |
| `cluster/kopiur`                | `repository_password`                            | Decrypting the Kopia repository |
| `cluster/kanidm`                | `backup_encryption_key`                          | Decrypting Kanidm backups       |
| `cluster/truenas-s3-kopiur`     | `username`, `password`                           | S3 keys for the `kopiur` bucket |
| `cluster/truenas-s3-cnpg`       | `username`, `password`                           | S3 keys for the `cnpg` bucket   |
| `cluster/truenas-s3-kanidm`     | `username`, `password`                           | S3 keys for the `kanidm` bucket |

They are read with your OpenBao login, or an agent's with `BAO_TOKEN` set
([.agents/instructions/openbao.instructions.md](../../.agents/instructions/openbao.instructions.md)).
The NAS OpenBao itself restores without OpenBao: its R2 keys and age key are read from
1Password (step 1).

The R2 token is scoped to the three `home-ops-*` buckets with Object Read &
Write. R2 storage is Standard class, so restores have no retrieval fee and no
egress charge.

## ⚠️ Read before starting: don't let the mirrors run against an empty TrueNAS

`offsite-sync` runs `rclone sync` **from** TrueNAS **to** R2. If the cluster is
running while the TrueNAS buckets are empty, the 04:00 run deletes R2 objects
to match, up to its `--max-delete 2000` cap per bucket. That is most of the CNPG
backups. The Kopia replication fails safely instead, since it can't open an empty
source repository, but don't rely on it.

So: **put the data back into TrueNAS before the cluster comes up**. If the
cluster is already running, suspend both mirrors first:

```sh
flux -n system suspend kustomization offsite-sync
flux -n system suspend kustomization kopiur-repository
kubectl -n system patch cronjob offsite-sync --type merge -p '{"spec":{"suspend":true}}'
kubectl -n system patch repositoryreplication r2 --type merge -p '{"spec":{"suspend":true}}'
```

Resume them (`flux resume ...`, which also reverts the two patches) only after
step 2 is verified.

## 1. Rebuild TrueNAS S3

1. Bring the S3 service back on `nas` so `https://s3.greyrock.io` answers
   (Traefik route: `docker/nas/02-traefik/docker-compose.yaml`).
2. Create the buckets `kopiur`, `cnpg` and `kanidm`.
3. Bring back the NAS OpenBao (below), then create one access key per bucket
   and store them in OpenBao, `kv/cluster/truenas-s3-kopiur`, `-cnpg` and
   `-kanidm` (`username` = access key, `password` = secret key), replacing the
   old values if they changed (a new version).

### OpenBao

The next steps read their keys from the NAS OpenBao. If it was lost with TrueNAS,
restore it from its snapshots in R2 first; that needs the unlocker on dns-01. The NAS's
`openbao-backup` container gets its R2 keys from OpenBao itself, so fetch the newest snapshot
from the workstation with the bucket's keys in 1Password and decrypt it straight into a
root-only file on the rebuilt NAS (bash, the owner's `op`, nothing is printed). These two reads
stay in 1Password on purpose, since an OpenBao restore cannot depend on OpenBao: when the
bucket's token changes in `kv/hosts/nas/cloudflare-r2-openbao-backups`, change it in
`OpenBao/Cloudflare - R2 - OpenBao Backups` too.

```sh
item='op://OpenBao/Cloudflare - R2 - OpenBao Backups'
export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$(op read "$item/access_key_id")"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$(op read "$item/secret_access_key")"
export RCLONE_CONFIG_R2_ENDPOINT="$(op read "$item/endpoint")"
object=$(mise x rclone -- rclone lsf r2:home-ops-openbao-backups | sort | tail -n 1)
mise x rclone -- rclone cat "r2:home-ops-openbao-backups/$object" |
  mise x age@1.4.0 -- age -d -i <(op read 'op://OpenBao/OpenBao Backups - age/password') |
  ssh nas.internal.greyrock.io 'sudo sh -c "umask 077; cat > /run/openbao-restore.snap"'
```

Then restore it into the rebuilt `openbao` container as the
[restore drill](../../scripts/openbao/README.md#restore-drill) describes for a real recovery
(skip the drill's own download, which goes through `openbao-backup`).

## 2. Copy R2 back into TrueNAS

Run from the repository on the workstation in bash or zsh, not fish (rclone and `bao` via mise; secrets come from OpenBao with your login, userpass while Pocket ID is down ([Owner logins](../../scripts/openbao/README.md#owner-logins)); nothing is printed):

```sh
export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=access_key_id cluster/cloudflare-r2-backups)"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=secret_access_key cluster/cloudflare-r2-backups)"
export RCLONE_CONFIG_R2_ENDPOINT="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=endpoint cluster/cloudflare-r2-backups)"

for pair in "kopiur:home-ops-kopiur-backups" "cnpg:home-ops-cnpg-backups" "kanidm:home-ops-kanidm-backups"; do
  bucket=$(echo "$pair" | cut -d: -f1); r2=$(echo "$pair" | cut -d: -f2); path="cluster/truenas-s3-$bucket"
  RCLONE_CONFIG_T_TYPE=s3 RCLONE_CONFIG_T_PROVIDER=Other RCLONE_CONFIG_T_ENDPOINT=https://s3.greyrock.io RCLONE_CONFIG_T_FORCE_PATH_STYLE=true \
  RCLONE_CONFIG_T_ACCESS_KEY_ID="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=username "$path")" \
  RCLONE_CONFIG_T_SECRET_ACCESS_KEY="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=password "$path")" \
    mise x rclone -- rclone copy "r2:$r2" "t:$bucket" --fast-list --transfers 8 --progress
done
```

`copy` never deletes, so re-running it after an interruption is safe. Expect
about 18 GB in total (Kopiur is most of it).

Verify that each pair matches with `rclone size r2:<r2-bucket> --fast-list` and
`rclone size t:<bucket> --fast-list`, using the same environment.

## 3. Bootstrap the cluster

Rendering the Talos configuration reads `kv/admin/talos` from the NAS OpenBao, so first make
sure it is up and unsealed and log in with userpass, since Pocket ID runs in the cluster
([Owner logins](../../scripts/openbao/README.md#owner-logins)). If the NAS
OpenBao was lost too, restore it first (step 1).

```sh
just k8s-bootstrap cluster
```

Flux then brings the apps up, and the data restores itself as each one is
created:

- **App volumes (Kopiur):** every app using `components/kopiur/backup` creates
  its PVC with `dataSourceRef: Restore/<app>`, which populates it from the
  newest snapshot of `SnapshotPolicy/<app>`. `onMissingSnapshot: Continue`
  means **an app whose snapshot can't be found starts with an empty volume**.
  That's another reason step 2 has to finish first.
- **Postgres (CNPG):** every cluster from `components/cnpg/pg18` has a permanent
  `bootstrap.recovery` stanza. A newly created cluster restores the latest base
  backup and replays WAL from its `<app>-postgres-pg18` prefix in `cnpg`, then
  carries on archiving to the same prefix. Don't use `initdb` or
  `just k8s seed-cnpg` here: those are for clusters that have no backups yet.

Watch for apps that came up empty:

```sh
kubectl get restores.kopiur.home-operations.com -A
kubectl get clusters.postgresql.cnpg.io -A
```

## 4. Restore Kanidm

Kanidm restores with an explicit `KanidmRestore`. Once `Kanidm/sso` is running
again:

1. Let kaniop rediscover the backups. `KanidmBackupSchedule/sso` scans the
   `kanidm` bucket and recreates `KanidmBackup` objects, labelled
   `kaniop.rs/discovered: "true"`:

   ```sh
   kubectl -n security get kanidmbackups --sort-by=.spec.backupId
   kubectl -n security get kanidmbackupschedule sso -o jsonpath='{.status.discovery.conditions[0].message}{"\n"}'
   ```

   Backups are stored under the **old** Kanidm UID
   (`sso/v1/tenants/security/clusters/<old-uid>/backups/<id>/`). Discovery for a
   rebuilt instance with a new UID hasn't been tested. If nothing shows up,
   create a `KanidmBackup` by hand with the `backupId` and `manifestKey`
   (`sso/v1/.../backups/<id>/manifest.json`) of the newest backup, taken from
   the bucket listing.

2. Restore the newest backup into the running instance. `restoreImage` must exactly
   equal the image the `sso` instance runs, or kaniop refuses the restore:

   ```yaml
   apiVersion: kaniop.rs/v1beta1
   kind: KanidmRestore
   metadata:
     name: sso-restore
     namespace: security
   spec:
     restoreImage: <kubectl -n security get kanidm sso -o jsonpath='{.spec.image}'>
     source:
       backupRef:
         name: <newest KanidmBackup name>
     targetRef:
       name: sso
       uid: <kubectl -n security get kanidm sso -o jsonpath='{.metadata.uid}'>
     safetyBackup:
       skip: true # nothing worth keeping in a freshly bootstrapped instance
   ```

## 5. Resume the mirrors and verify

1. Resume anything suspended above.
2. Trigger a replication run instead of waiting for 05:00, and check it:

   ```sh
   kubectl -n system annotate repositoryreplication r2 kopiur.home-operations.com/run-requested="$(date -u +%Y-%m-%dT%H:%M:%SZ)" --overwrite
   kubectl -n system get repositoryreplication r2 -o jsonpath='{.status.manualRun}{"\n"}'
   ```

3. Optionally, prove the R2 Kopia copy opens independently of the cluster:

   ```sh
   D=$(mktemp -d); export KOPIA_CONFIG_PATH=$D/r2.config KOPIA_CACHE_DIRECTORY=$D/cache KOPIA_LOG_DIR=$D/logs
   export KOPIA_PASSWORD="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=repository_password cluster/kopiur)"
   mise x kopia@latest -- kopia repository connect s3 --readonly --bucket home-ops-kopiur-backups --region auto \
     --endpoint "$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=endpoint cluster/cloudflare-r2-backups | sed 's#https://##')" \
     --access-key "$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=access_key_id cluster/cloudflare-r2-backups)" \
     --secret-access-key "$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=secret_access_key cluster/cloudflare-r2-backups)"
   mise x kopia@latest -- kopia snapshot list --all
   rm -rf "$D"
   ```

## If TrueNAS can't be rebuilt for a while

You can run the cluster directly against R2, but it touches several manifests
and new backups then land only in R2:

- `kubernetes/apps/system/kopiur/repository/clusterrepository.yaml`: set the
  backend to the R2 endpoint, bucket `home-ops-kopiur-backups`, `region: auto`,
  and `secretRef: kopiur-r2-secret`.
- `kubernetes/components/cnpg/base/`: set `CNPG_ENDPOINT` and `CNPG_BUCKET`
  (per app in `ks.yaml` or as component defaults), and point the objectstore
  ExternalSecret at `cluster/cloudflare-r2-backups` in the `openbao` store (`access_key_id` /
  `secret_access_key` instead of `username` / `password`).
- `kubernetes/apps/security/kanidm-operator/instance/backup-repository.yaml`:
  set the endpoint, bucket and credentials to R2.
- Suspend `offsite-sync` and `RepositoryReplication/r2`, because source and
  destination would be the same.

Once TrueNAS is back, copy R2 into it (step 2) and revert those changes.
