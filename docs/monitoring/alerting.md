# Alerting

Every alert ends up in Pushover. There are four independent senders:

| Sender                            | Config                                                                  | Pushover app token                               |
| --------------------------------- | ----------------------------------------------------------------------- | ---------------------------------------------------------- |
| Alertmanager (cluster)            | `kubernetes/apps/observability/kube-prometheus-stack/app/`              | `op://Kubernetes/pushover-alertmanager`                         |
| Gatus on public-edge                | nix-config `nixos/modules/public-edge.nix`                                | nix-config `secrets/<host>/pushover-gatus.yaml`                                |
| Gatus on resolver-01 and resolver-02       | nix-config `nixos/modules/resolver.nix` | nix-config `secrets/<host>/pushover-gatus.yaml`                                |
| gatus-cadshosting (cluster)       | `kubernetes/apps/observability/gatus-cadshosting/app/resources/config.yaml` | `op://Kubernetes/pushover-gatus`                                |

The user key for all four is `userkey_todd`, in `op://Kubernetes/pushover` for the cluster and nix-config `secrets/<host>/pushover.yaml` for the hosts.

The cluster Gatus (`status.greyrock.io`, `kubernetes/apps/observability/gatus/`) sends
nothing. It has no `alerting` block and Prometheus doesn't scrape it, so the
`GatusEndpointDown` and `GatusEndpointExposed` rules in its `prometheusrule.yaml` never have
data and never fire. Its checks (connectivity, external, internal, and the vps pings for
fluxer, public-edge, resolver-01 and resolver-02) are a status page only.

## Cluster: Prometheus and Alertmanager

Alertmanager routing (`alertmanagerconfig.yaml`):

- `Watchdog` (always firing) goes to the `gatus-heartbeat` receiver about every 4m (a 2m30s
  repeat, sent on the 2m group-interval tick): one webhook
  each to the Gatus on public-edge, resolver-01 and resolver-02 (their `home/heartbeat`), with
  its own token from `op://Kubernetes/gatus`, the same as in the hosts' sops files (nix-config `secrets/<host>/gatus.yaml`); see below.
- `InfoInhibitor` goes nowhere.
- Everything else goes to Pushover, warnings included. Critical inhibits warning for the same
  `alertname` and `namespace`. Repeats every 12h.

`TechnitiumBackupMissing` (warning, 30m): no dns-01 Technitium backup has reached B2 in
26 h; see [DNS and DHCP](../network/dns-dhcp.md#backups).

`CominDeploymentFailed` (warning, 15m; `prometheusrules/comin.yaml`): comin on a NixOS host
reports a failed deployment, evaluation or build of nix-config. The desktops sleep and power off:
a host that is not scraped has no samples, so the rule stays quiet, and `TargetDown` is silenced
for the `comin` job. `TargetDown` counts down targets per job, so the silence covers the servers in
the job too; a server that is down still raises `TargetDown` for its node-exporter job.

`CominStuck` (warning, 15m; `prometheusrules/comin.yaml`): comin fetched a new commit but neither evaluates nor builds it,
which happens when commits follow each other faster than a host builds. `sudo systemctl restart comin` on the host fixes it.

`KeaConfigNotApplied` (warning, 10m; `prometheusrules/kea.yaml`): the running Kea on the host `gateway` does not have the wanted
configuration, because it was refused or not applied; Kea keeps the last good one. From `kea_config_applied` (1 applied, 0 not), read
through node-exporter. No host reports it yet: the gateway is not installed and not a scrape target.

Reboots (`prometheusrules/nixos-reboot.yaml`), from `nixos_reboot_required`, which every NixOS host with a node-exporter
reports: 1 while the deployed kernel is not the running one. `NixosRebootRequired` (warning, 1h): a host that never reboots
itself (fluxer, the desktops, the NAS) needs one. `NixosAutoRebootMissed` (warning, 4d): one that reboots
itself every other night (even or odd days, 04:30, nix-config `docs/servers/README.md`) did not; `journalctl -u auto-reboot` says why. The
desktops' node-exporters are a job of their own, `node-exporter-desktops`, with `TargetDown` silenced as for `comin`.

ZFS on the NAS (`prometheusrules/zfs.yaml`): `ZfsScrubOverdue` (warning, 1h: the last finished scrub of a pool is more than 40
days ago; they run monthly) and `ZfsScrubErrors` (critical, 15m: it found errors), from `zfs_scrub_last_end_timestamp_seconds` and
`zfs_scrub_last_errors`, which `zfs-scrub-metric` on the NAS writes every few minutes.

RustFS on the NAS (`prometheusrules/rustfs.yaml`): `RustfsDiskMissing` (critical, 15m: one of its four disks is not mounted or does not
answer; it reads with two and writes with three). `BlackboxProbeFailed` covers `https://s3.greyrock.io/health/ready`, which the cluster Gatus shows too.

OpenBao (`prometheusrules/openbao.yaml`; both instances carry `openbao=nas` or
`openbao=unlocker`): `OpenBaoSealed` (critical, 5m), `OpenBaoDown` (critical, 10m: its
metrics listener does not answer), `OpenBaoAuditFailing` (critical: an audit write failed),
`OpenBaoSnapshotMissing` (warning, 30m: no NAS snapshot has reached B2 in 26 h) and
`OpenBaoUnlockerCertExpiring` (warning, 30m: the unlocker's certificate expires within 90
days, or the nightly check stopped reporting it). `bao.greyrock.io` is in the blackbox
`tls-certs` probe; see [the NAS](../nas/README.md#openbao).

`OpenBaoKvPurgeMissing` (warning, 30m; beside the app in `security/openbao-kv-purge/`): the daily
KV purge has not succeeded in 26 h; a failed run also raises `KubeJobFailed`. See
[openbao-kv-purge](../../kubernetes/apps/security/openbao-kv-purge/README.md#alerts).

`UnleashedBackupMissing` (warning, 30m; beside the app in `network/unleashed-backup/`): the daily Wi-Fi controller backup has
not succeeded in 26 h. See [unleashed-backup](../../kubernetes/apps/network/unleashed-backup/README.md#alerts).

The mirrors to B2 (warning, 30m; each beside its app in `system/`): `OffsiteSyncMissing` (`cnpg` and `nextcloud`) and
`KopiurReplicationMissing` (`kopiur`, from `status.lastReplicated` through kube-state-metrics) fire when the last success is
over 26 h old, or when its metric is missing, which says nothing about the mirror itself: check kube-state-metrics first. See
[Offsite copy](../backups/README.md#offsite-copy-backblaze-b2).

PostgreSQL backups (`kubernetes/apps/database/cloudnative-pg/plugin/prometheusrule.yaml`), for every CloudNativePG cluster:
`PostgresWALArchivingFailing` (critical, 15m: the last WAL archive attempt failed) and `PostgresBackupTooOld` (critical, 1h: the
last base backup is over 36 h old, or there is none).

Silences are managed by silence-operator (`kubernetes/apps/observability/silence-operator/silences/`):
`KubeHpaMaxedOut`, `NodeMemoryHighUtilization` on nas, and `TargetDown` for the `comin` job (the
desktops sleep).

Rules: all kube-prometheus-stack default rules are on (including `TargetDown`, warning after
10m, for any scrape target), plus the PrometheusRules shipped next to each app. Prometheus
picks up every ServiceMonitor, PodMonitor, Probe, ScrapeConfig and PrometheusRule in the
cluster.

What Prometheus scrapes outside the cluster (on the LAN or over WireGuard):

| What                 | Targets                                                                  | Where it's defined                                  |
| -------------------- | ------------------------------------------------------------------------ | --------------------------------------------------- |
| node-exporter        | nas, dns-01, dns-02, tailscale-exit-01, resolver-01 and resolver-02 (the cluster nodes in-cluster) | `kube-prometheus-stack/app/scrapeconfigs/`          |
| node-exporter-desktops | todds-desktop and todds-workstation                                    | `kube-prometheus-stack/app/scrapeconfigs/`          |
| smartctl-exporter    | nas, dns-01, dns-02 and tailscale-exit-01                                          | `kube-prometheus-stack/app/scrapeconfigs/`          |
| zfs_exporter         | nas (`:9134`, firewall open to the cluster nodes only)                    | `kube-prometheus-stack/app/scrapeconfigs/`          |
| CenterClick NTP      | time1–4 metrics                                                          | `kube-prometheus-stack/app/scrapeconfigs/`          |
| comin                | todds-desktop, todds-workstation, tailscale-exit-01, dns-01 and dns-02 (`:4243`, firewall open to the cluster nodes only), fluxer, resolver-01 and resolver-02 (`:4243` on their tunnels, open to k8s-01 only), public-edge (`:4243` on its tunnel, a trusted interface) | `kube-prometheus-stack/app/scrapeconfigs/`          |
| knot-upstream        | Knot Resolver on resolver-01 and resolver-02 (`:9153/knot/metrics` on their tunnels, open to k8s-01 only) | `kube-prometheus-stack/app/scrapeconfigs/`          |
| OpenBao              | the NAS OpenBao (`nas:9201`) and the unlocker (`10.1.20.23:9201`), `/v1/sys/metrics` | `kube-prometheus-stack/app/scrapeconfigs/`          |
| Blackbox ICMP        | nas, home (HA), both iotawatts, the Bambu printer                 | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox TCP / TLS   | nas NFS (2049); the certificates on `home.internal.greyrock.io` and `bao.greyrock.io` | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox HTTP        | CenterClick flash status, time1–4; RustFS's `/health/ready`              | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox DNS         | dns-01 and dns-02 (`dns_home`, `dns_home_public`); resolver-01 and resolver-02 over the tunnels (`dns_upstream`) | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox ICMP tunnel | resolver-01 and resolver-02 tunnel IPs (`wg_upstream`)                            | `blackbox-exporter/app/probes.yaml`                 |

DNS alerts (`blackbox-exporter/app/helmrelease.yaml`). `dns_home` asks for
`dns-probe.internal.greyrock.io` (a NetBox record, 192.0.2.1), so it tests only that
Technitium answers; `dns_home_public` asks for `cloudflare.com`, which goes through
resolver-01/resolver-02. The resolver-01/resolver-02 probes carry a `host` label.

| Alert                  | Fires when                                                              | Severity, for |
| ---------------------- | ----------------------------------------------------------------------- | ------------- |
| `HomeDnsDown`          | dns-01 fails `dns_home` (every captured client depends on it)           | critical, 2m  |
| `HomeDnsDegraded`      | dns-02 fails `dns_home`                                                 | warning, 5m   |
| `HomeDnsPublicFailing` | dns-01 or dns-02 passes `dns_home` but fails `dns_home_public` while an upstream answers | warning, 5m |
| `UpstreamDnsDegraded`  | one VPS fails DNS or its tunnel ping                                    | warning, 5m   |
| `UpstreamDnsDown`      | neither VPS answers DNS                                                 | critical, 2m  |

These jobs are excluded from `BlackboxProbeFailed`. With both home resolvers down the cluster
cannot resolve Pushover; the resolver-01 and resolver-02 Gatus alert instead.

Outside the LAN the node-exporters of public-edge, fluxer, resolver-01 and resolver-02 are
scraped, over their tunnels, and so is Knot Resolver on the resolvers (their DNS is probed over the tunnels too).

## public-edge Gatus

Two endpoints, both alerting (3 failures to alert, 2 successes to resolve):

- `home/heartbeat`: external endpoint, 5m heartbeat. The cluster's Watchdog pushes to it, so it
  alerts when Prometheus, Alertmanager, the cluster or home's internet stops.
- `home/status page`: fetches `https://status.greyrock.io`. That name resolves to public-edge,
  whose Caddy (layer4) passes it to home's envoy-external (10.1.25.41), which serves the cluster
  Gatus. This checks the whole public edge path end to end.

public-edge itself going down: its Watchdog webhook fails and
`AlertmanagerClusterFailedToSendAlerts` (critical, 5m) fires to Pushover. The alert names
Alertmanager, not public-edge.

### Open-resolver checks

Six more endpoints in group `dns-upstream`, every 5m, alerting: for resolver-01's and resolver-02's
public IPs, UDP 53 must not return NOERROR, and TCP 53 and 853 must not connect. Healthy
means no answer.

## resolver-01 and resolver-02 Gatus

Each VPS takes the Watchdog heartbeat and checks home DNS's outside names over its tunnel, and
resolves through Quad9, not home DNS, so it still alerts when every home resolver is down. Status pages:
`https://status-resolver-01.greyrock.io`, `https://status-resolver-02.greyrock.io` (Internal
only, through the tunnel).

- `home/heartbeat`: external endpoint, 5m heartbeat, as on public-edge. The cluster's Watchdog
  pushes to `https://status-resolver-0N.greyrock.io` over the tunnel (from k8s-01,
  10.1.20.10, allowed to 443 on `wg-home`), so it alerts when the tunnel, home's internet, the
  cluster or Alertmanager stops. Token: `op://Kubernetes/gatus`, and nix-config `secrets/<host>/gatus.yaml` for the hosts,
  `resolver_0N_home_heartbeat_token`. 3 failures (5m each without a push) to alert, 2 pushes to
  resolve.
- `home-dns/dns-01 | public name`, `home-dns/dns-02 | public name`: each server must resolve
  `cloudflare.com`, every 1m, 3 failures to alert, 2 successes to resolve. No tunnel gate.

Home DNS is otherwise watched by the cluster's blackbox probes (`HomeDns*`). When both home DNS
servers fail outright, the cluster resolves through them and can no longer reach Pushover or the
`status-*` names, so every heartbeat stops and all three Gatus alert. When home DNS answers its
own names but no outside names, the heartbeats keep going (the `status-*` names are dns-01's own
records) while Alertmanager cannot resolve Pushover: the public-name checks cover that, from
both VPSs.

### A dead VPS or tunnel

Tested 2026-12-12 by stopping `wg-quick@wg-home` on resolver-02 (minutes after the stop):

- A resolver's tunnel down: in the cluster, `UpstreamDnsDegraded` (the `wg_upstream` ping and
  `dns_upstream` probe, ~5), `AlertmanagerFailedToSendAlerts` and
  `AlertmanagerClusterFailedToSendAlerts` (that resolver's webhook fails, ~10), and `TargetDown`
  for its node-exporter (~11); on the resolver, its two public-name checks (~3) and
  `home/heartbeat` (~19). Restarting the tunnel
  resolves the heartbeat within about 3 minutes; the failed-to-send alerts clear about 15
  minutes after the last failure (a 15m rate window).
- A resolver VPS down: the same cluster alerts; its own Gatus sends nothing.
- public-edge down: Alertmanager's webhook to it fails, as described under public-edge Gatus.
- Home's internet, the cluster or Alertmanager down: all three Gatus alert on `home/heartbeat`;
  the resolvers still reach Pushover, as they resolve through Quad9.

The failed-to-send alerts name the `webhook` integration, not the Gatus it failed to reach:
webhooks carry only the heartbeats, so they mean a Gatus (or the path to it) is unreachable.

## gatus-cadshosting (fluxer)

| Endpoint                         | Alert                                                                    |
| -------------------------------- | ------------------------------------------------------------------------ |
| `fluxer.cadshosting.com`         | `/_health`, default alert (3 failures at 1m, 2 successes to resolve)      |
| `fluxer.cadshosting.com api`     | `/api/v1/_health`, same                                                   |
| `fluxer backup`                  | heartbeat from `fluxer-backup-sweep`, 25h; alerts on the first `success=false` or missed push, resolves on one success |
| `trusttracker.cadshosting.com`   | none                                                                     |

The fluxer VPS going down shows up as both Fluxer checks failing. Its host metrics (disk,
memory) come from node-exporter, scraped over its tunnel.

## Adding an alert

- A check that Gatus runs: add `alerts: [{type: pushover}]` to the endpoint in a Gatus that
  has an `alerting.pushover` block (public-edge or gatus-cadshosting). Adding it to the cluster
  Gatus does nothing until that Gatus gets its own `alerting` block.
- A metric: add a PrometheusRule next to the app. Before relying on it, check that the
  metric has series in Prometheus (`count(<metric>)`). A rule on a metric nobody scrapes is
  healthy and silent forever, which is how the Gatus rules ended up dead. Some metrics
  (several miroir and kopiur gauges) only exist while their condition holds; those can't be
  checked ahead of time.

## Checking it

- Alertmanager: `kubectl -n observability port-forward svc/kube-prometheus-stack-alertmanager 9093`,
  then `/api/v2/status` (running config), `/api/v2/alerts`, `/api/v2/silences`.
- Prometheus: `kubectl -n observability port-forward pod/prometheus-kube-prometheus-stack-0 9090`,
  then `/api/v1/rules` and `/api/v1/targets`. `alertmanager_notifications_total` and
  `alertmanager_notifications_failed_total` by `integration` show whether Pushover and the
  Watchdog webhook are getting through.
- Gatus sends: the Gatus log shows `[config.ValidateAlertingConfig] configuredProviders=[pushover]`
  at startup and `Sending pushover alert` for each notification
  (`kubectl -n observability logs deploy/gatus-cadshosting`; on public-edge `journalctl -u gatus`).
- Gatus state: `https://status.cadshosting.com/api/v1/endpoints/statuses`. For public-edge's
  Gatus, curl it from public-edge itself.
- Public DNS: DNS from the LAN is captured, including DoH and `@1.1.1.1`. Resolve public names
  from public-edge or fluxer (`getent hosts <name>`).
