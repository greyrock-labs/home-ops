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

S3 (`s3.greyrock.io`) is TrueNAS's built-in S3 service (systemd unit `truenas_s3`, binary
`s3d`, configured in the TrueNAS UI), listening on `10.1.20.12:9000` and published through
Traefik's file provider. Its `kopiur`, `cnpg` and `kanidm` backup buckets live on the `drone`
pool under `/mnt/drone/s3/`; see [Storage and backups](../../docs/backups/README.md).

## Host configuration

`ansible/nas/playbook.yaml` (user `truenas_admin`) installs doco-cd and its secrets.
TrueNAS itself (pools, shares, users) is configured in the TrueNAS UI, not from this
repository.

```sh
ansible-playbook -i nas.internal.greyrock.io, ansible/nas/playbook.yaml
```

Adding or changing an app here: follow the [add-docker-app skill](../../.agents/skills/add-docker-app/SKILL.md).
