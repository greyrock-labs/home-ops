# Restoring from the Cloudflare R2 offsite copy

Use this when the NAS (`nas`) and its S3 data are gone, with or without the
cluster. If only the cluster is lost and S3 on `nas` is intact, skip to
[Bootstrap the cluster](#3-bootstrap-the-cluster).

## What is where

Everything that matters is backed up to S3 on `nas` (`https://s3.greyrock.io`) and mirrored
nightly to R2. The buckets are in [Garage](../nas/README.md#garage).

| Bucket on `nas` | R2 bucket                 | Contents                                                      | Mirrored by                                             |
| -------------- | ------------------------- | ------------------------------------------------------------- | ------------------------------------------------------- |
| `kopiur`       | `home-ops-kopiur-backups` | Kopia repository with every app PVC (`ClusterRepository/nas`) | `RepositoryReplication/r2`, 05:00 America/New_York      |
| `cnpg`         | `home-ops-cnpg-backups`   | CloudNativePG base backups + WAL, one prefix per cluster      | `CronJob/offsite-sync` (rclone), 04:00 America/New_York |
| `nextcloud`    | `home-ops-nextcloud-backups` | Nextcloud's file contents, encrypted; names are in its database | The same job, after `cnpg`                              |

The mirrors live in `system`: `kubernetes/apps/system/kopiur/repository/` and
`kubernetes/apps/system/offsite-sync/`. The R2 copy can lag the NAS by up to a
day.

Not backed up anywhere: the regenerable cache volumes (`plex-cache`, `jellyfin-metadata`, `radarr-cache`,
`sabnzbd-cache`) and `silo-meilisearch`, which rebuild themselves. `jellyfin-metadata` holds only
extracted subtitles; Jellyfin's images are on the backed-up `jellyfin` volume.

### Secrets you need (OpenBao on the NAS)

| Path (`kv/`)                    | Keys                                             | Used for                        |
| ------------------------------- | ------------------------------------------------ | ------------------------------- |
| `cluster/cloudflare-r2-backups` | `access_key_id`, `secret_access_key`, `endpoint` | Reading the R2 buckets          |
| `cluster/kopiur`                | `repository_password`                            | Decrypting the Kopia repository |
| `cluster/garage-s3-kopiur`      | `access_key_id`, `secret_access_key`             | S3 keys for the `kopiur` bucket |
| `cluster/garage-s3-cnpg`        | `access_key_id`, `secret_access_key`             | S3 keys for the `cnpg` bucket   |
| `cluster/garage-s3-offsite-sync-cnpg` | `access_key_id`, `secret_access_key`       | `offsite-sync`, reading `cnpg`  |
| `cluster/cloudflare-r2-nextcloud` | `access_key_id`, `secret_access_key`, `endpoint` | Reading `home-ops-nextcloud-backups` |
| `cluster/rclone-crypt-nextcloud` | `password`, `password2`                         | Decrypting it                   |
| `cluster/garage-s3-nextcloud`   | `access_key_id`, `secret_access_key`             | S3 keys for the `nextcloud` bucket |
| `cluster/garage-s3-offsite-sync-nextcloud` | `access_key_id`, `secret_access_key`  | `offsite-sync`, reading `nextcloud` |
| `cluster/garage-s3-silo`        | `access_key_id`, `secret_access_key`             | S3 keys for `silo-assets` and `silo-private` |

They are read with your OpenBao login, or an agent's with `BAO_TOKEN` set
([.agents/instructions/openbao.instructions.md](../../.agents/instructions/openbao.instructions.md)).
The NAS OpenBao itself restores without OpenBao: its R2 keys and age key are read from
1Password (step 1).

The R2 token is scoped to the three `home-ops-*` buckets with Object Read &
Write. R2 storage is Standard class, so restores have no retrieval fee and no
egress charge.

## ⚠️ Read before starting: don't let the mirrors run against empty buckets

`offsite-sync` runs `rclone sync` **from** the NAS's `cnpg` bucket **to** R2. If the cluster is
running while that bucket is empty, the 04:00 run deletes R2 objects
to match, up to its `--max-delete 2000` cap. That is most of the CNPG
backups. An empty `nextcloud` bucket moves up to 2000 objects from `current/` to `deleted/`, where they stay for 30 days. The Kopia replication fails safely instead, since it can't open an empty
source repository, but don't rely on it.

So: **put the data back on the NAS before the cluster comes up**. If the
cluster is already running, suspend both mirrors first:

```sh
flux -n system suspend kustomization offsite-sync
flux -n system suspend kustomization kopiur-repository
kubectl -n system patch cronjob offsite-sync --type merge -p '{"spec":{"suspend":true}}'
kubectl -n system patch repositoryreplication r2 --type merge -p '{"spec":{"suspend":true}}'
```

Resume them (`flux resume ...`, which also reverts the two patches) only after
step 2 is verified.

## 1. Rebuild S3 on the NAS

1. Install NixOS on `nas` again ([nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/nas.md)), with its pools and datasets.
2. Bring back the NAS OpenBao (below): every other service on the NAS gets its secrets from it.
3. Garage needs its two datasets and
   `kv/hosts/nas/garage` ([Garage](../nas/README.md#garage)). If they were lost it starts
   empty: create the buckets and their keys, and store each key's ID and secret in its OpenBao path
   above (`access_key_id`, `secret_access_key`), a new version. `offsite-sync` only reads:

   ```sh
   sudo garage bucket create kopiur
   sudo garage key create kopiur
   sudo garage bucket allow --read --write --key kopiur kopiur
   sudo garage bucket create cnpg
   sudo garage key create cnpg
   sudo garage key create offsite-sync-cnpg
   sudo garage bucket allow --read --write --key cnpg cnpg
   sudo garage bucket allow --read --key offsite-sync-cnpg cnpg
   ```

### OpenBao

The next steps read their keys from the NAS OpenBao. If it was lost with the NAS,
restore it from its snapshots in R2 first; that needs the unlocker on dns-01. The NAS's
`openbao-backup` job gets its R2 keys from OpenBao itself, so fetch the newest snapshot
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

Then restore it into the new, empty OpenBao as the
[restore drill](../../scripts/openbao/README.md#restore-drill) describes for a real recovery
(skip the drill's own download).

## 2. Copy R2 back to the NAS

Run from the repository on the workstation in bash or zsh, not fish (rclone and `bao` via mise; secrets come from OpenBao with your login, userpass while Pocket ID is down ([Owner logins](../../scripts/openbao/README.md#owner-logins)); nothing is printed):

```sh
export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=access_key_id cluster/cloudflare-r2-backups)"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=secret_access_key cluster/cloudflare-r2-backups)"
export RCLONE_CONFIG_R2_ENDPOINT="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field=endpoint cluster/cloudflare-r2-backups)"

while read -r bucket r2 path id secret; do
  RCLONE_CONFIG_T_TYPE=s3 RCLONE_CONFIG_T_PROVIDER=Other RCLONE_CONFIG_T_ENDPOINT=https://s3.greyrock.io RCLONE_CONFIG_T_FORCE_PATH_STYLE=true \
  RCLONE_CONFIG_T_ACCESS_KEY_ID="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field="$id" "$path")" \
  RCLONE_CONFIG_T_SECRET_ACCESS_KEY="$(mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field="$secret" "$path")" \
    mise x rclone -- rclone copy "r2:$r2" "t:$bucket" --fast-list --transfers 8 --progress </dev/null
done <<'EOF'
kopiur home-ops-kopiur-backups cluster/garage-s3-kopiur access_key_id secret_access_key
cnpg home-ops-cnpg-backups cluster/garage-s3-cnpg access_key_id secret_access_key
EOF
```

`copy` never deletes, so re-running it after an interruption is safe. Expect
about 60 GB in total (Kopiur is most of it).

Verify that each pair matches with `rclone size r2:<r2-bucket> --fast-list` and
`rclone size t:<bucket> --fast-list`, using the same environment.

### Nextcloud's files

Tested on 2026-12-24: the database was recovered from R2 into a temporary cluster, every file it listed was in the copy, and all 332 user files came back identical.

In the same shell, copy the files back through `crypt`. `deleted/` then fills in objects that the restored database still lists but a later run removed;
copy the days since the last database backup, or all of them. Extra objects do no harm.

```sh
b() { mise x -- bao kv get -address=https://bao.greyrock.io -mount=kv -field="$2" "cluster/$1"; }
export RCLONE_CONFIG_N_TYPE=s3 RCLONE_CONFIG_N_PROVIDER=Cloudflare RCLONE_CONFIG_N_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_N_ACCESS_KEY_ID="$(b cloudflare-r2-nextcloud access_key_id)" RCLONE_CONFIG_N_SECRET_ACCESS_KEY="$(b cloudflare-r2-nextcloud secret_access_key)" RCLONE_CONFIG_N_ENDPOINT="$(b cloudflare-r2-nextcloud endpoint)"
export RCLONE_CONFIG_C_TYPE=crypt RCLONE_CONFIG_C_REMOTE=n:home-ops-nextcloud-backups
export RCLONE_CONFIG_C_PASSWORD="$(b rclone-crypt-nextcloud password | tr -d '\n' | mise x rclone -- rclone obscure -)" RCLONE_CONFIG_C_PASSWORD2="$(b rclone-crypt-nextcloud password2 | tr -d '\n' | mise x rclone -- rclone obscure -)"
export RCLONE_CONFIG_NT_TYPE=s3 RCLONE_CONFIG_NT_PROVIDER=Other RCLONE_CONFIG_NT_ENDPOINT=https://s3.greyrock.io RCLONE_CONFIG_NT_FORCE_PATH_STYLE=true
export RCLONE_CONFIG_NT_ACCESS_KEY_ID="$(b garage-s3-nextcloud access_key_id)" RCLONE_CONFIG_NT_SECRET_ACCESS_KEY="$(b garage-s3-nextcloud secret_access_key)"
mise x rclone -- rclone copy c:current nt:nextcloud --fast-list --transfers 8 --progress
mise x rclone -- rclone lsf --dirs-only c:deleted | sort -r | while read -r d; do mise x rclone -- rclone copy "c:deleted/$d" nt:nextcloud --ignore-existing </dev/null; done
```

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

## 4. Resume the mirrors and verify

1. Resume anything suspended above.
2. Trigger a replication run instead of waiting for 05:00, and check it:

   ```sh
   kubectl -n system annotate repositoryreplication r2 kopiur.home-operations.com/run-requested="$(date -u +%Y-%m-%dT%H:%M:%SZ)" --overwrite
   kubectl -n system get repositoryreplication r2 -o jsonpath='{.status.manualRun}{"\n"}'
   ```

   The first run after a copy uploads the whole Kopia repository again: `kopia repository sync-to` copies every
   blob that is newer at the source, and a copy gives each one a new time. It deletes nothing for that reason.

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

## If the NAS can't be rebuilt for a while

You can run the cluster directly against R2, but it touches several manifests
and new backups then land only in R2:

- `kubernetes/apps/system/kopiur/repository/clusterrepository.yaml`: set the
  backend to the R2 endpoint, bucket `home-ops-kopiur-backups`, `region: auto`,
  and `secretRef: kopiur-r2-secret`.
- `kubernetes/components/cnpg/base/`: set `CNPG_ENDPOINT` and `CNPG_BUCKET`
  (per app in `ks.yaml` or as component defaults), and point the objectstore
  ExternalSecret at `cluster/cloudflare-r2-backups` in the `openbao` store (same field names).
- Suspend `offsite-sync` and `RepositoryReplication/r2`, because source and
  destination would be the same.

Once the NAS is back, copy R2 to it (step 2) and revert those changes.
