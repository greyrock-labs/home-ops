# nas

The NAS (`10.1.20.12`, VLAN 20) runs NixOS: the ZFS pool `tank` (media, documents, backups), NFS for the
cluster, S3 for backups, the main OpenBao and a container registry. Its configuration is in
[nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/nas.md) (`nixos/hosts/nas/`,
`nixos/modules/nas/`) and deployed by comin; that page has the reasons, the decisions and the install. This page is how to
operate what the rest of this repository depends on. Drive layout: [drive inventory](drive-inventory.md).

| Service | What it does |
| --- | --- |
| FRR | announces `10.1.25.21/32`, the address of the names below, over BGP (AS 64515) to `office-gw` and `office-crs309` |
| Caddy | reverse proxy on `10.1.25.21` with a wildcard certificate for `*.greyrock.io` |
| NFS | v4 only, `/mnt/tank/media` and `/mnt/tank/apps/paperless`, for the cluster nodes alone |
| [Garage](#garage) | S3 at `s3.greyrock.io` |
| garage-ui | Garage's web interface at `garage.greyrock.io`, login through Pocket ID (group `garage-admins`) |
| [OpenBao](#openbao) | `bao.greyrock.io`, unsealed through the unlocker on dns-01; a nightly snapshot goes to B2 |
| zot | container registry at `registry.greyrock.io` |
| CoolerControl | fan control through the BMC, at `coolercontrol.greyrock.io` |
| sanoid, `zfs-scrub-metric` | ZFS snapshots; the last scrub of each pool as metrics ([alerting](../monitoring/alerting.md)) |
| zfs_exporter | space of each pool and dataset as metrics, for the Grafana dashboard "ZFS" |

The names are declared beside each service in nix-config and written by external-dns
([platform](../platform.md#gateways-and-routes)). The host's secrets come from OpenBao through its
own agent (AppRole `nas`, bound to `10.1.25.21`; [scripts/openbao/README.md](../../scripts/openbao/README.md)). Logins are over
SSH as `todd`.

## Garage

[Garage](https://garagehq.deuxfleurs.fr/) holds every bucket.

- **Names:** consumers use `s3.greyrock.io`, region `us-east-1`, path-style requests only. `garage.greyrock.io` is garage-ui and answers no S3 request.
  From the internet only reads of `silo-assets` and `silo-private` get through ([Silo](../apps.md#media)).
- **Storage:** `tank/garage/meta` (metadata, SQLite) and `tank/garage/data` (objects), on the hard drives until RustFS takes over, owned by `3006:3006` with mode `0700`.
  Both are needed to read anything. Garage copies its metadata every 6 hours into `snapshots/` in the metadata directory and
  keeps the last two; a ZFS snapshot of that directory may be inconsistent. The layout gives the node a capacity of 1800G.
- **One node, no replica:** `metadata_fsync` and `data_fsync` are on, so an acknowledged write is on disk.
- **Version:** nixpkgs' `garage_2`, updated with nix-config's `flake.lock`.
- **CLI:** on the NAS, `sudo garage status`.
- **Buckets:** `niks3-cache`, `restic-todds-workstation`, `restic-todds-desktop`, `restic-andys-desktop`, `cnpg`,
  `kopiur`, `kritika-cache`, `nextcloud`, `silo-assets`, `silo-private`. A key has access to its own bucket and no other; garage-ui's reads all of them.
- **Lifecycle rules:** only a key with `--owner` on the bucket may read or set them (`bucket allow --owner`). `niks3` has it, because
  niks3 installs a rule at its start that aborts incomplete uploads under `nar/` after 2 days, and `silo`, because Silo sets the
  CORS rule on its buckets at its start; every other key has read and write at most. `kritika-cache` has a rule, set by hand,
  that expires objects after 3 days, and a quota of 20 GiB.

Secrets, one per consumer. The S3 keys have the fields `access_key_id` and `secret_access_key`; Garage issues and revokes
them (`garage key delete --yes <name>`).

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| none (random value) | generated, not issued | `kv/hosts/nas/garage#rpc_secret` | Garage |
| `kopiur` | Garage on `nas` | `kv/cluster/garage-s3-kopiur` | kopiur, bucket `kopiur` |
| `cnpg` | Garage on `nas` | `kv/cluster/garage-s3-cnpg` | CloudNativePG, bucket `cnpg` |
| `offsite-sync-cnpg` | Garage on `nas` | `kv/cluster/garage-s3-offsite-sync-cnpg` | `offsite-sync`, bucket `cnpg`, read-only |
| `niks3` | Garage on `nas` | `kv/cluster/garage-s3-niks3` | niks3, bucket `niks3-cache` |
| `kritika` | Garage on `nas` | `kv/cluster/garage-s3-kritika` | Kritika, bucket `kritika-cache` |
| `nextcloud` | Garage on `nas` | `kv/cluster/garage-s3-nextcloud` | Nextcloud, bucket `nextcloud` |
| `offsite-sync-nextcloud` | Garage on `nas` | `kv/cluster/garage-s3-offsite-sync-nextcloud` | `offsite-sync`, bucket `nextcloud`, read-only |
| `silo` | Garage on `nas` | `kv/cluster/garage-s3-silo` | Silo, buckets `silo-assets` and `silo-private` |
| `restic-todds-desktop` | Garage on `nas` | `kv/workstation/garage-s3-restic-todds-desktop` | restic on `todds-desktop`, bucket `restic-todds-desktop` |
| `restic-todds-workstation` | Garage on `nas` | `kv/workstation/garage-s3-restic-todds-workstation` | restic on `todds-workstation`, bucket `restic-todds-workstation` |
| `restic-andys-desktop` | Garage on `nas` | `kv/workstation/garage-s3-restic-andys-desktop` | restic on `andys-desktop` (not installed yet), bucket `restic-andys-desktop` |
| S3 key `garage-ui` | Garage on `nas` | `kv/hosts/nas/garage-s3-garage-ui` | garage-ui, read-only on every bucket |
| admin token `garage-ui` | Garage on `nas` (`garage admin-token delete` revokes it) | `kv/hosts/nas/garage-ui-admin-token#token` | garage-ui; it manages buckets, keys and their grants, and can read every key's secret, but cannot make admin tokens |
| OIDC client `garage-ui` | Pocket ID (`PocketIDOIDCClient`) | `kv/cluster-push/pocket-id-garage-ui#client_id`, `#client_secret` | garage-ui |

## RustFS

[RustFS](https://rustfs.com/) will replace Garage; the [design](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/nas-rustfs.md) and
the [plan](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/nas-rustfs-plan.md), which shows what is done, are in nix-config. Its data is on four XFS SSDs, `/mnt/rustfs/0` to `3`; any two
hold everything, writing needs three. Its Console is `rustfs.greyrock.io`, with a login through Pocket ID for the group `rustfs-admins`. No consumer uses it yet.

| Name at the issuer | Issuer | Stored at (OpenBao) | Used by |
| --- | --- | --- | --- |
| none (random values) | generated, not issued | `kv/hosts/nas/rustfs#access_key`, `#secret_key` | RustFS's root user, for setup and for when Pocket ID is down |
| OIDC client `rustfs` | Pocket ID (`PocketIDOIDCClient`) | `kv/cluster-push/pocket-id-rustfs#client_id`, `#client_secret` | RustFS |

## OpenBao

The main OpenBao ([scripts/openbao/README.md](../../scripts/openbao/README.md#design)), one node with Raft storage, at
`https://bao.greyrock.io` through Caddy.

- **Storage:** `/mnt/tank/apps/openbao/data` (Raft), `/mnt/tank/apps/openbao/audit` (the audit log), both of the user
  `openbao` (`2003:2003`), and `/mnt/tank/apps/openbao/backup` (the snapshot job's token, root only).
- **Unsealing:** `seal "transit"` with the key `nas-unseal` on the unlocker at `https://10.1.20.23:8200`
  ([dns-dhcp.md](../network/dns-dhcp.md#openbao-unlocker)), by address, trusting only the unseal CA. Its token (orphan,
  periodic `768h`, renewed by the seal at every start and while it runs) and that CA are documents in the owner's 1Password
  vault `OpenBao`, which no service account reads; the install places them in `/var/lib/openbao-seal`. If the unlocker is down when
  OpenBao starts, OpenBao exits and systemd restarts it until the unlocker answers (`OpenBaoDown` fires meanwhile). A running
  OpenBao does not need the unlocker.
- **Clients and addresses:** OpenBao listens without TLS on `10.1.25.21:8200`, for this host only (the firewall does not open
  the port). Caddy replaces any `X-Forwarded-For` a client sends and OpenBao trusts the header from `10.1.25.21`, so it sees each
  client's real address, which the AppRoles are bound to.
- **Audit:** a file device, declared in the configuration (2.7 refuses audit devices enabled through the API). Its path is
  `/openbao/audit/audit.log`, which only the unit sees, bound to the directory above: the path and the description are in the Raft
  data too and must stay the same. logrotate renames and compresses it nightly and keeps 90 days.
- **Metrics:** a second listener serves only `/v1/sys/metrics`, unauthenticated, on `10.1.20.12:9201`, open to the cluster nodes.
  It answers while sealed. Alerts: [alerting](../monitoring/alerting.md).
- **Backups:** `openbao-backup.timer`, every night at 08:45 UTC. The job renews its token, takes a Raft snapshot, encrypts it with age to
  the recipient in `kv/hosts/nas/openbao-backups-age` (a post-quantum hybrid key, `age1pq1…`, so decrypting needs age 1.3.0 or
  newer; the private key is only in 1Password, `op://OpenBao/OpenBao Backups - age`) and uploads it to the B2 bucket
  `home-ops-openbao-backups` as `nas-<UTC time>.snap.age`, with a key limited to that bucket
  (`kv/hosts/nas/backblaze-b2-openbao-backups`). It reports `openbao_snapshot_last_success_timestamp_seconds` and, after checking
  the certificate the unlocker serves against the CA, `openbao_unseal_tls_not_after_seconds`. A snapshot is still sealed by
  `nas-unseal`, so restoring it needs the unlocker or the break-glass backup of that key. The job's token (policy
  `openbao-snapshot`, periodic `768h`) never leaves the NAS. Run one now: `sudo systemctl start openbao-backup`.
- **Initialising, break-glass, the restore drill and the owner's logins:** [scripts/openbao/README.md](../../scripts/openbao/README.md).
- **Health**, on the NAS:

  ```sh
  curl -s http://10.1.25.21:8200/v1/sys/seal-status | jq .sealed
  ```
