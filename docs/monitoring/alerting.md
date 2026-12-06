# Alerting

Every alert ends up in Pushover. There are three independent senders:

| Sender                            | Config                                                                  | Pushover app (1Password)                                   |
| --------------------------------- | ----------------------------------------------------------------------- | ---------------------------------------------------------- |
| Alertmanager (cluster)            | `kubernetes/apps/observability/kube-prometheus-stack/app/`              | `Kubernetes/Pushover - Alertmanager`                       |
| Gatus on skedaddle                | `docker/skedaddle/04-gatus/config/config.yaml`                          | `Docker/Pushover - Gatus`                                  |
| gatus-cadshosting (cluster)       | `kubernetes/apps/observability/gatus-cadshosting/app/resources/config.yaml` | `Kubernetes/Pushover - Alertmanager` (the cluster store can't read the `Docker` vault) |

The user key for all three is `Infrastructure - Automation/Pushover` (`userkey_todd`).

The cluster Gatus (`status.greyrock.io`, `kubernetes/apps/observability/gatus/`) sends
nothing. It has no `alerting` block and Prometheus doesn't scrape it, so the
`GatusEndpointDown` and `GatusEndpointExposed` rules in its `prometheusrule.yaml` never have
data and never fire. Its checks (connectivity, external, internal, and the vps pings for
hullabaloo and skedaddle) are a status page only.

## Cluster: Prometheus and Alertmanager

Alertmanager routing (`alertmanagerconfig.yaml`):

- `Watchdog` (always firing) goes to the `skedaddle-heartbeat` webhook every 2m30s; see below.
- `InfoInhibitor` goes nowhere.
- Everything else goes to Pushover, warnings included. Critical inhibits warning for the same
  `alertname` and `namespace`. Repeats every 12h.

Silences are managed by silence-operator (`kubernetes/apps/observability/silence-operator/silences/`):
`KubeHpaMaxedOut`, and `NodeMemoryHighUtilization` on codswallop.

Rules: all kube-prometheus-stack default rules are on (including `TargetDown`, warning after
10m, for any scrape target), plus the PrometheusRules shipped next to each app. Prometheus
picks up every ServiceMonitor, PodMonitor, Probe, ScrapeConfig and PrometheusRule in the
cluster.

What Prometheus scrapes outside the cluster (all on the LAN):

| What                 | Targets                                                                  | Where it's defined                                  |
| -------------------- | ------------------------------------------------------------------------ | --------------------------------------------------- |
| node-exporter        | codswallop, gabble, hobnob, gallivant (and kerfuffle in-cluster)         | `kube-prometheus-stack/app/scrapeconfigs/`          |
| smartctl-exporter    | the same five                                                            | `kube-prometheus-stack/app/scrapeconfigs/`          |
| CenterClick NTP      | time1–4 metrics                                                          | `kube-prometheus-stack/app/scrapeconfigs/`          |
| Blackbox ICMP        | codswallop, home (HA), both iotawatts, the Bambu printer                 | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox TCP / TLS   | codswallop NFS (2049); the certificate on `home.internal.greyrock.io`    | `blackbox-exporter/app/probes.yaml`                 |
| Blackbox HTTP        | CenterClick flash status, time1–4                                        | `blackbox-exporter/app/probes.yaml`                 |

Nothing outside the LAN is scraped: no metrics from skedaddle or hullabaloo.

## skedaddle Gatus

Two endpoints, both alerting (3 failures to alert, 2 successes to resolve):

- `home/heartbeat`: external endpoint, 5m heartbeat. The cluster's Watchdog pushes to it, so it
  alerts when Prometheus, Alertmanager, the cluster or home's internet stops.
- `home/status page`: fetches `https://status.greyrock.io`. That name resolves to skedaddle,
  whose caddy-l4 passes it to home's envoy-external (10.1.25.41), which serves the cluster
  Gatus. This checks the whole public edge path end to end.

skedaddle itself going down: the Watchdog webhook fails and
`AlertmanagerClusterFailedToSendAlerts` (critical, 5m) fires to Pushover. The alert names
Alertmanager, not skedaddle.

## gatus-cadshosting (hullabaloo and Fluxer)

| Endpoint                         | Alert                                                                    |
| -------------------------------- | ------------------------------------------------------------------------ |
| `fluxer.cadshosting.com`         | `/_health`, default alert (3 failures at 1m, 2 successes to resolve)      |
| `fluxer.cadshosting.com api`     | `/api/v1/_health`, same                                                   |
| `fluxer backup`                  | heartbeat from `fluxer-backup-sweep`, 25h; alerts on the first `success=false` or missed push, resolves on one success |
| `trusttracker.cadshosting.com`   | none                                                                     |

hullabaloo going down shows up as both Fluxer checks failing. There is no host monitoring
(disk, memory) on hullabaloo.

## Adding an alert

- A check that Gatus runs: add `alerts: [{type: pushover}]` to the endpoint in a Gatus that
  has an `alerting.pushover` block (skedaddle or gatus-cadshosting). Adding it to the cluster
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
  (`kubectl -n observability logs deploy/gatus-cadshosting`; on skedaddle `sudo docker logs gatus`).
- Gatus state: `https://status.cadshosting.com/api/v1/endpoints/statuses`. For skedaddle's
  Gatus, curl it from skedaddle itself.
- Public DNS: DNS from the LAN is captured, including DoH and `@1.1.1.1`. Resolve public names
  from skedaddle or hullabaloo (`getent hosts <name>`).
