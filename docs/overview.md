# Overview

What runs where, how the pieces connect, and how a change in this repository reaches each of
them. Every other page goes deeper into one part of this picture.

## The pieces

| Piece                        | What it is                                                                         | Configured from                                                       |
| ---------------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| Network                      | MikroTik switches, Ruckus ICX switches and Unleashed Wi-Fi              | By hand (and generators), recorded in NetBox                          |
| `k8s-01`                  | The Kubernetes cluster: a Talos control-plane node, `10.1.20.10`, the CI worker `k8s-02` (`10.1.20.31`) and Scrypted's detection worker `k8s-03` (`10.1.20.33`) | `kubernetes/` through Flux                                            |
| `nas`                        | The NAS, on NixOS: storage, S3 for backups, OpenBao, a container registry ([nas](nas/README.md)) | [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/nas/`, deployed by comin |
| `dns-01`, `dns-02`           | Two NUCs: DNS (Technitium) and DHCP (Kea), as a pair, on NixOS ([DNS and DHCP](network/dns-dhcp.md)) | [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/dns-01/`, `nixos/hosts/dns-02/`, deployed by comin |
| `tailscale-exit-01`          | NixOS host: Tailscale subnet router and exit node for remote access to the LAN     | [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/tailscale-exit-01/`, deployed by comin |
| `public-edge`                | RackNerd VPS: the public edge for `*.greyrock.io` and `*.cadshosting.com`          | NixOS, [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/public-edge/`, deployed by comin |
| `fluxer`                     | RackNerd VPS: Fluxer at `fluxer.cadshosting.com`, independent of home              | NixOS, [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/fluxer/`, deployed by comin; see [Fluxer](fluxer.md) |
| `resolver-01`, `resolver-02` | RackNerd VPSs: recursive resolvers (Knot Resolver) that home Technitium forwards to over WireGuard | NixOS, [nix-config](https://github.com/greyrock-labs/nix-config) `nixos/hosts/resolver-01/`, `nixos/hosts/resolver-02/`, deployed by comin |
| Home Assistant               | Home automation, at `10.1.10.3`, outside the cluster                               | Home Assistant itself; snapshots in `docs/homeassistant/`             |
| deSEC                        | DNS for all public zones, with DNSSEC ([public zones](platform.md#public-zones))   | external-dns from the cluster; by hand                                |
| Backblaze B2                 | Offsite backups ([storage and backups](backups/README.md))                         | by hand                                                               |

## Network in one paragraph

[`gateway`](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/gateway.md) (NixOS, nix-config) is the only gateway to the internet. `office-crs309` routes the Internal
(VLAN 10, `10.1.10.0/24`) and Servers (VLAN 20, `10.1.20.0/24`) networks; every other VLAN is
routed on `gateway`. The cluster's load-balancer addresses come from `10.1.25.0/24`, which is
not a VLAN: Cilium announces each address as a /32 over BGP. dns-01 (`10.1.20.23`) and dns-02
(`10.1.20.25`) answer DNS for everything, including the Talos node. NetBox is the source of
truth for addresses, VLANs, devices and DHCP reservations. Details: [Network](README.md#2-network) and [NetBox](network/netbox.md).

| VLAN | Name      | Prefix             | Notes                                     |
| ---- | --------- | ------------------ | ----------------------------------------- |
| 10   | Internal  | `10.1.10.0/24`     | Gateway on `office-crs309`                |
| 20   | Servers   | `10.1.20.0/24`     | Gateway on `office-crs309`                |
| 30   | Container | `10.1.30.0/24`     | Nothing on it                             |
| 50   | IoT       | `10.1.50.0/24`     |                                           |
| 60   | Cameras   | `10.1.60.0/24`     |                                           |
| 99   | Mgmt      | `10.1.99.0/24`     | Switch and AP management                  |
| 4000 | Guest     | `192.168.23.0/24`  |                                           |
| 4001 | Work      | `192.168.24.0/24`  | Internet only                             |
| 4090 | Transit   | `10.255.0.0/30`    | `gateway` ↔ `office-crs309`               |

## How traffic gets in

- **From the LAN:** internal routes' names resolve to `envoy-internal` (`10.1.25.42`), public routes' names under
  `greyrock.io` to `envoy-external` (`10.1.25.41`). The NixOS hosts' services have their own addresses. external-dns publishes a
  route's name to Technitium, to public DNS or to both, as [its label](platform.md#gateways-and-routes) says.
- **From the internet:** public names resolve to `public-edge`. It forwards over a dedicated
  WireGuard tunnel to `gateway`, which delivers to `envoy-external` (`10.1.25.41`). Nothing
  at home is exposed directly. Details: [Public edge](network/public-edge.md).
- **Remote access:** Tailscale through `tailscale-exit-01`, which advertises the home prefixes and acts
  as an exit node.

Some services have their own load-balancer address instead of a route: the Kubernetes API
(`10.1.25.50`), Plex (`10.1.25.63`), syslog into VictoriaLogs
(`10.1.25.44`) and the two BIND secondaries (`10.1.25.45`, `10.1.25.46`;
[BIND in the cluster](network/dns-dhcp.md#bind-in-the-cluster)).

## How a change reaches each piece

The repository lives on GitHub at [greyrock-labs/home-ops](https://github.com/greyrock-labs/home-ops). Every change goes
through a pull request; merging to `main` is deploying.

| What changed       | How it is deployed                                                                                                                                              |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `kubernetes/`      | A GitHub webhook calls the Flux `Receiver`, Flux fetches the new revision and every Kustomization reconciles. The 1-hour interval is only a fallback. |
| The NixOS hosts    | Configured in [nix-config](https://github.com/greyrock-labs/nix-config), not here: comin on each host polls its `main` and switches to it.                                                 |
| `kubernetes/talos/`| Rendered with `scripts/openbao/inject.py` (OpenBao) and applied by hand with the `just talos` recipes.                                                          |
| Network gear       | Changed by hand on the devices, then recorded in NetBox. DHCP reservations and DNS names flow the other way: from NetBox to Kea and Technitium.                 |

Renovate opens dependency PRs and GitHub merges each one that kritika (score 5, low risk) or the owner
approves; kritika reviews and scores every pull request except releases and those from forks, and its check is
required on `main` but passes whatever the score. Details:
[How things operate](operations.md).

## Where data lives

- **Application volumes** use the miroir storage classes (`miroir-local`, `miroir-replicated`)
  on `k8s-01`; `k8s-02` has its own pool for the CI job volumes.
- **Backups** go to S3 on `nas` (`s3.greyrock.io`): kopiur snapshots every app volume, and
  CloudNativePG streams base backups and WAL. Both are mirrored nightly to Backblaze B2.
  Details: [Restoring from B2](backups/restore-from-b2.md).
- **Secrets** live in OpenBao on the NAS ([scripts/openbao/README.md](../scripts/openbao/README.md)).
  External Secrets in the cluster, the NixOS hosts' OpenBao Agents, the Talos templates and the agents
  read OpenBao. OpenBao's own break-glass material (its seal files, the
  owner's fallback login and the B2 key and age key its restore needs) is kept outside it, in the
  owner's 1Password. 1Password is to replace OpenBao: its Connect server runs in the cluster, but no app reads it yet
  ([platform](platform.md#secrets)).

## Where to look when something is wrong

Alerts from the cluster (Alertmanager and gatus-cadshosting) and from Gatus on `public-edge`,
`resolver-01` and `resolver-02` all end up in Pushover. Metrics are in Prometheus and Grafana, logs (including syslog from the network gear) in VictoriaLogs.
Details: [Monitoring](monitoring/README.md) and [Alerting](monitoring/alerting.md).
