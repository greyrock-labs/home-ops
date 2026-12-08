# public-edge

RackNerd VPS that is the public edge for `*.greyrock.io` and `*.cadshosting.com`. Public names
resolve here; traffic is passed through a WireGuard tunnel to `office-gw` and on to
`envoy-external` in the cluster. The full path, ports and failure modes are in
[Public edge](../../docs/network/public-edge.md).

## Stacks

Deployed by doco-cd from this directory (see [How things operate](../../docs/operations.md#docker-hosts-dockerhost)).

| Stack         | What it does                                                                                       |
| ------------- | -------------------------------------------------------------------------------------------------- |
| `01-crowdsec` | CrowdSec agent. Sends alerts to the cluster's CrowdSec local API, which holds every decision.      |
| `03-caddy-l4` | Layer-4 Caddy: passes public HTTPS, HTTP and SSH through to the tunnel, and answers a few names itself. |
| `04-gatus`    | Gatus checks of home from outside, with Pushover alerts. See [Alerting](../../docs/monitoring/alerting.md#public-edge-gatus). |

## Host configuration

`ansible/public-edge/playbook.yaml` configures everything outside the stacks, by tag: packages,
users and SSH, the firewall, Docker, doco-cd, the `public-edge` WireGuard tunnel and route,
the CrowdSec firewall bouncer, and `geo-block` (country blocklists).

```sh
ansible-playbook -i public-edge.vps.greyrock.io, ansible/public-edge/playbook.yaml
```

Add `--tags <tag>` to apply one part, for example `--tags public-edge`.
