# Storage and backups

Where data lives and how it is protected. For recovery after losing the NAS or the cluster,
see [Restoring from the Cloudflare R2 offsite copy](restore-from-r2.md).

## Where data lives

| Data                                   | Where                                                                   |
| -------------------------------------- | ----------------------------------------------------------------------- |
| App volumes (config, state)            | miroir volumes on `kerfuffle` (`miroir-local` storage class)            |
| Media and documents                    | `nas` pool `tank` over NFS (`/mnt/tank/media`, `/mnt/tank/apps/paperless`) |
| PostgreSQL databases                   | CloudNativePG clusters on miroir volumes                                |
| Backups                                | TrueNAS's S3 service on `nas` (`https://s3.greyrock.io`, pool `drone`), mirrored to Cloudflare R2 |

The NAS hardware and drive layout are in the
[NAS drive inventory](../nas/drive-inventory.md).

## App volumes: kopiur

An app opts in by including the `kopiur` component (`kubernetes/components/kopiur/backup/`) in
its `ks.yaml`. The component creates:

- the app's PVC, with a `dataSourceRef` pointing at a kopiur `Restore`. A newly created PVC is
  filled from the app's latest snapshot, so recreating an app restores its data. If no snapshot
  is found the app starts with an empty volume (`onMissingSnapshot: Continue`).
- a `SnapshotPolicy` and an hourly `SnapshotSchedule` (spread over the hour), writing to the
  `ClusterRepository` `nas`, the `kopiur` bucket on `nas`. Retention: 24 hourly and 7
  daily snapshots. Compression is zstd, except for already-compressed file types.

Variables in the app's `ks.yaml` (`KOPIUR_CAPACITY`, `KOPIUR_CLAIM`, `KOPIUR_MOVER_UID`, …)
adjust size, claim name and the user the mover runs as.

The Kopia web UI at `https://kopia.greyrock.io` (`kubernetes/apps/system/kopia/`) browses the
repository.

To put an older snapshot back into a running app's volume, see
[Restore one app's volume](../runbooks.md#restore-one-apps-volume).

## Databases: CloudNativePG

Each cluster built from `kubernetes/components/cnpg/` writes WAL continuously and a base backup
every night at 02:00 (`CNPG_BACKUP_SCHEDULE`) to the `cnpg` bucket on `nas`, one prefix
per cluster.

Every cluster has a permanent `bootstrap.recovery` stanza: a newly created cluster restores the
latest base backup, replays WAL from its prefix, and carries on archiving there. That prefix has
to exist first, so a brand new database is seeded once with `just k8s seed-cnpg <ns> <ks>`
before its app is pushed. Seeding is never part of disaster recovery, and `initdb` is not a
fix for a cluster that fails to recover.

`kritika-postgres` is deliberately not backed up.

## Offsite copy: Cloudflare R2

| TrueNAS bucket | R2 bucket                 | Mirrored by                                              |
| -------------- | ------------------------- | -------------------------------------------------------- |
| `kopiur`       | `home-ops-kopiur-backups` | kopiur `RepositoryReplication/r2`, 05:00 America/New_York |
| `cnpg`         | `home-ops-cnpg-backups`   | `CronJob/offsite-sync` (rclone), 04:00 America/New_York  |
| `kanidm`       | `home-ops-kanidm-backups` | `CronJob/offsite-sync` (rclone), 04:00 America/New_York  |

The R2 copy can lag TrueNAS by up to a day.

## Outside the cluster

| Data                            | Backup                                                                                                                                                |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Technitium on `dns-01`/`dns-02` | Nightly from `dns-01`, age-encrypted, straight to R2 bucket `home-ops-technitium-backups`; see [dns-01 README](../../docker/dns-01/README.md#backups) |
| Fluxer on the `fluxer` VPS      | Fluxer's own backups, age-encrypted, to R2; see [fluxer README](../../docker/fluxer/README.md#backups)                                                |

## Not backed up

Regenerable caches (`plex-cache`, `jellyfin-metadata`, `radarr-cache`, `sabnzbd-cache`) and
`kritika-postgres`. `jellyfin-metadata` holds only extracted subtitles; Jellyfin's images and
the Intro Skipper database are on the backed-up `jellyfin` volume, because `jellyfin.db`
references the image files and does not fetch them again if they are lost. The current list is kept in
[restore-from-r2.md](restore-from-r2.md#what-is-where).
