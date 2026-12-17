# nas

TrueNAS SCALE NAS (`10.1.20.12`, VLAN 20). It holds the `tank` pool (media, documents and
backups), serves NFS to the cluster and S3 for backups, and runs a few containers alongside
TrueNAS. Drive layout: [NAS drive inventory](../../docs/nas/drive-inventory.md).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack             | What it does                                                                                     |
| ----------------- | ------------------------------------------------------------------------------------------------ |
| `00-frr`          | FRR announces `10.1.25.21/32` (Traefik's address) over BGP (AS 64515) to `office-gw` and `office-crs309`, the same way the cluster announces its load balancers. |
| `01-dexd`         | Watches Docker labels and writes the matching `greyrock.io` records to Technitium, pointing at `10.1.25.21`. |
| `02-traefik`      | Reverse proxy for `*.greyrock.io` on this host, with a wildcard certificate. Docker provider with `exposedByDefault: false`, plus an inline file provider for services TrueNAS runs itself. |
| `03-exporters`    | node-exporter and smartctl-exporter, scraped by the cluster's Prometheus.                         |
| `05-coolercontrol`| Fan control, at `coolercontrol.greyrock.io`.                                                     |
| `06-zot`          | Container registry at `registry.greyrock.io`.                                                    |
| `07-openbao`      | OpenBao at `bao.greyrock.io`, unsealed through the unlocker on dns-01; its nightly snapshot to R2. See [OpenBao](#openbao). |

S3 (`s3.greyrock.io`) is TrueNAS's built-in S3 service (systemd unit `truenas_s3`, binary
`s3d`, configured in the TrueNAS UI), listening on `10.1.20.12:9000` and published through
Traefik's file provider. Its `kopiur`, `cnpg` and `kanidm` backup buckets live on the `drone`
pool under `/mnt/drone/s3/`; see [Storage and backups](../../docs/backups/README.md).

## Host configuration

`ansible/nas/playbook.yaml` (user `truenas_admin`) installs doco-cd and its secrets, and
OpenBao's seal files (tag `openbao`, below).
TrueNAS itself (pools, shares, users) is configured in the TrueNAS UI, not from this
repository.

```sh
ansible-playbook -i nas.internal.greyrock.io, ansible/nas/playbook.yaml
```

## OpenBao

The main OpenBao (`docs/plan.md`), one node with Raft storage, at `https://bao.greyrock.io`
through Traefik (the wildcard certificate; dexd writes the record).

- **Stack:** `07-openbao/openbao.yaml` and `config.hcl`, deployed by its own document
  (`name: openbao`) in `.doco-cd.yaml`. The compose file's name is not a default one, so
  auto-discovery skips the directory and the stack inherits none of the base document's
  external secrets: it reads nothing from 1Password or OpenBao at deploy time.
- **Storage:** plain directories in the `tank/apps` dataset, like the other stacks, owned by
  the image's `openbao` user (uid 100, gid 1000): `/mnt/tank/apps/openbao/data` (Raft),
  `/mnt/tank/apps/openbao/audit` (the audit log) and `/mnt/tank/apps/openbao/backup` (the
  snapshot job's token, root only).
- **Unsealing:** `seal "transit"` with the key `nas-unseal` on the unlocker at
  `https://10.1.20.23:8200` ([docker/dns-01/README.md](../dns-01/README.md#openbao-unlocker)),
  by address, trusting only the unseal CA. Its token (orphan, periodic `768h`, renewed by the
  seal at every start and while it runs) and that CA are documents in the owner's 1Password
  vault `OpenBao`, which no service account reads; the playbook places them in
  `/home/truenas_admin/.config/openbao`, outside the dataset, and restarts OpenBao when they
  change. Each `op` call in that run prompts:

  ```sh
  ansible-playbook -i nas.internal.greyrock.io, ansible/nas/playbook.yaml --tags openbao
  ```

  If the unlocker is down when OpenBao starts, the seal cannot be configured and OpenBao exits;
  Docker restarts it until the unlocker answers, and it then unseals within seconds
  (`OpenBaoDown` fires meanwhile). A running OpenBao does not need the unlocker: it stayed
  unsealed through a reboot of dns-01.
- **Routing:** Traefik's docker provider routes only to healthy containers, and the
  healthcheck passes only while OpenBao is unsealed, so `bao.greyrock.io` answers 404 while it
  is sealed (the blackbox probe fails beside `OpenBaoSealed`). Commands on the NAS go through
  `docker exec` and need no route.
- **Clients and addresses:** Traefik replaces any `X-Forwarded-For` a client sends, and OpenBao
  trusts the header from the `apps` network (`172.16.9.0/24`), so it sees each client's real
  address. If the `apps` network is ever recreated with another subnet, `config.hcl` follows.
- **Audit:** a file device, declared in `config.hcl` (2.7 refuses audit devices enabled
  through the API). `start.sh`, the container's command, runs OpenBao and every night at 00:05
  renames the log, sends OpenBao SIGHUP (it reopens the file), compresses the old one and
  deletes those older than 90 days. It lives in the same container, so it restarts with
  OpenBao; a separate container sharing OpenBao's PID namespace was not restarted by Docker
  after OpenBao restarted.
- **No reconciliation:** doco-cd restarts unhealthy containers by default, and OpenBao is
  unhealthy whenever it is sealed; the `openbao` document turns that off, since the seal retries
  the unlocker every few seconds by itself.
- **Metrics:** a second listener serves only `/v1/sys/metrics`, unauthenticated, published on
  `10.1.20.12:9201` (the NAS has no host firewall, so anyone on the LAN can read them; they
  hold no secrets). It answers while sealed. Alerts: [alerting](../../docs/monitoring/alerting.md).
- **Backups:** `07-openbao/openbao-backup.yaml` and `backup.sh`, deployed by the
  `openbao-backup` document, which lists only its own secrets. Every night at 08:45 UTC it
  renews its token, takes a Raft snapshot over the `apps` network, encrypts it with age to the
  recipient in `op://Docker/OpenBao Backups - age` (a post-quantum hybrid key, `age1pq1…`, so
  decrypting needs age 1.3.0 or newer; the private key is only in 1Password) and
  uploads it to R2 bucket `home-ops-openbao-backups` as `nas-<UTC time>.snap.age`, with a
  token limited to that bucket (`op://Docker/Cloudflare - R2 - OpenBao Backups`). It writes
  `openbao_snapshot_last_success_timestamp_seconds` to `/mnt/tank/apps/node-exporter`, which
  node-exporter reads as textfiles. The same run checks the certificate the unlocker serves
  against the CA and writes `openbao_unseal_tls_not_after_seconds`: Prometheus cannot reach
  the unlocker's API. A snapshot is still sealed by `nas-unseal`, so restoring it needs the
  unlocker or the break-glass backup of that key. Its token (policy `openbao-snapshot`:
  snapshot read and `renew-self`, periodic `768h`) never leaves the NAS: `nas-init.sh` writes it
  to `/mnt/tank/apps/openbao/backup/snapshot-token`.

  Run one now: `sudo docker exec openbao-backup /backup/backup.sh now`.
- **Initialising, break-glass and the owner's logins:** [scripts/openbao/README.md](../../scripts/openbao/README.md).
- **Health:** `docker ps` shows the container healthy only when it is unsealed:

  ```sh
  sudo docker exec openbao bao status -address=http://127.0.0.1:8200
  ```

Adding or changing an app here: follow the [add-docker-app skill](../../.agents/skills/add-docker-app/SKILL.md).
