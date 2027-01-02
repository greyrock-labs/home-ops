# Monitoring

What collects metrics, logs and health checks, and where to look at them. How alerts are sent
is in [Alerting](alerting.md).

## At a glance

| What               | Tool                                       | Where                               | Config                                              |
| ------------------ | ------------------------------------------ | ----------------------------------- | --------------------------------------------------- |
| Metrics            | Prometheus (kube-prometheus-stack)         | `https://prometheus.greyrock.io`    | `kubernetes/apps/observability/kube-prometheus-stack/` |
| Alert routing      | Alertmanager                               | `https://alertmanager.greyrock.io`  | same, `alertmanagerconfig.yaml`                     |
| Dashboards         | Grafana (grafana-operator)                 | `https://grafana.greyrock.io`       | `observability/grafana-operator/`                   |
| Logs               | VictoriaLogs                               | `https://victoria-logs.greyrock.io` | `observability/victoria-logs/`                      |
| Status page        | Gatus (cluster)                            | `https://status.greyrock.io`        | `observability/gatus/`                              |
| External checks    | Gatus on `public-edge`, `resolver-01` and `resolver-02`; gatus-cadshosting | see [Alerting](alerting.md) | nix-config `nixos/modules/public-edge.nix` (public-edge), `nixos/modules/resolver.nix` (resolvers), `observability/gatus-cadshosting/` |
| README badges      | kromgo                                     | `https://kromgo.greyrock.io`        | `observability/kromgo/`                             |

## Metrics

Prometheus keeps 14 days, capped at 50 GB. It picks up every ServiceMonitor, PodMonitor,
Probe, ScrapeConfig and PrometheusRule in the cluster, so an app brings its own monitoring:
put the monitor and its rules next to the app.

Sources:

- **Cluster:** kube-state-metrics, node-exporter and smartctl-exporter on every node, and the
  apps' own monitors.
- **Hosts on the LAN:** node-exporter and smartctl-exporter on `gateway`, `nas`, `dns-01`, `dns-02` and
  `tailscale-exit-01`, from their NixOS configuration in nix-config; all scraped through `kube-prometheus-stack/app/scrapeconfigs/`.
  `gateway` is scraped by its address, 10.255.0.1.
  `nas` also has zfs_exporter (port 9134): the space of each pool and dataset.
- **NixOS desktops:** node-exporter on `todds-desktop` and `todds-workstation` (job `node-exporter-desktops`), for the reboot alert.
- **NixOS hosts:** comin's exporter (port 4243) on `gateway`, `todds-desktop.internal.greyrock.io`,
  `todds-workstation.internal.greyrock.io`, `tailscale-exit-01.internal.greyrock.io`,
  `dns-01.internal.greyrock.io`, `dns-02.internal.greyrock.io`, `fluxer.internal.greyrock.io`, `public-edge.internal.greyrock.io`, `resolver-01.internal.greyrock.io`, `resolver-02.internal.greyrock.io` and `nas.internal.greyrock.io` (the four VPSs over their tunnels, like their
  node-exporters), the deployment status of
  [nix-config](https://github.com/greyrock-labs/nix-config); see
  [alerting](alerting.md#cluster-prometheus-and-alertmanager).
- **Probes:** blackbox-exporter (`observability/blackbox-exporter/`) pings and checks devices
  that don't export metrics: the NAS, Home Assistant, the NTP servers, the printer. It also
  checks DNS: `dns_home` and `dns_home_public` against Technitium on `dns-01` and `dns-02`,
  `dns_upstream` against the [upstream resolvers](../network/upstream-dns.md) on `resolver-01` and
  `resolver-02` over their WireGuard tunnels, and `wg_upstream` pings the tunnel addresses.
- **Google Cloud:** stackdriver-exporter reads Gemini API usage for Scrypted's LLM plugin, every
  5 minutes.

Outside the LAN the node-exporters of `public-edge`, `fluxer`, `resolver-01` and `resolver-02` are
scraped, over their tunnels, and Knot Resolver on the two resolvers (job `knot-upstream`); Fluxer itself is watched by gatus-cadshosting, and the DNS of
`resolver-01` and `resolver-02` is probed over the tunnels.

prometheus-adapter exposes `probe_success` to Kubernetes as an external metric. The zeroscaler
component uses it to scale NFS-dependent apps to zero while the NFS probe fails.

## Dashboards

Grafana is managed by grafana-operator: the instance is in
`observability/grafana-operator/instance/` and signs in through Pocket ID. Dashboards, folders and
data sources are Kubernetes resources (`GrafanaDashboard`, `GrafanaFolder`,
`GrafanaDatasource`) kept next to the app they belong to, and selected by the label
`dashboards: grafana`. Renovate keeps dashboards imported from grafana.com up to date and
merges them automatically.

The dashboard "ZFS" is our own (`kube-prometheus-stack/app/resources/zfs.json`): pool health, space and scrubs, and the
size, snapshots and compression of each dataset.

## Logs

VictoriaLogs keeps 14 days. The victoria-logs collector ships container logs from the
cluster. Network gear sends syslog to `10.1.25.44:514` (UDP); see [Syslog](../network/syslog.md).

Two more ways in are for the NixOS router and the DNS nodes of nix-config's
[DNS and router plan](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/dns-redesign-plan.md), which are not in use yet:

- Their journals, by Vector, to `https://logs-insert.greyrock.io/insert/jsonline`. That host has this one path, and only the
  router (`10.255.0.1`) and ns-01 to ns-03 (`10.1.20.34` to `.36`) may use it, and no other machine (`observability/victoria-logs/app/securitypolicy.yaml`). Pods count as trusted there.
- The router's kernel messages (netconsole) to `10.1.25.44:6666` (UDP), for what it says when it can no longer write a log. Only `10.255.0.1` gets in.
  They carry `log_source=netconsole`; the lines are plain text, without a severity.

## Health checks

- The cluster Gatus at `https://status.greyrock.io` is a status page only. It sends no alerts.
- Gatus on `public-edge` checks home from outside, including a heartbeat from the cluster's
  Alertmanager Watchdog, and checks that `resolver-01` and `resolver-02` are not open resolvers.
- Gatus on `resolver-01` and `resolver-02` takes the same heartbeat over its tunnel, and checks that
  dns-01 and dns-02 resolve outside names. Both alert when the cluster cannot reach Pushover
  itself: the heartbeat when home DNS is down, the public-name checks when it answers only its own
  names.
- gatus-cadshosting watches Fluxer on the `fluxer` VPS.

Details, and how to add a check that alerts: [Alerting](alerting.md).

## For agents

The `grafana_*` MCP tools (`observability/grafana-mcp/`, through Agent Gateway) query
Prometheus, dashboards and alert rules; Grafana reads logs from VictoriaLogs through its data
source. Use them for read-only investigation instead of port-forwarding.
grafana-mcp runs read-only with the tool groups for products this cluster lacks (Loki, Tempo,
Pyroscope, OnCall, Incident, Asserts) and for snapshots and provisioning turned off; enable a
group again with its `--disable-*` flag removed if the product is added.
