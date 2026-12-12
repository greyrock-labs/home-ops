# Applications

Every application in the cluster, by namespace. Each lives in
`kubernetes/apps/<namespace>/<app>/`. "Gateway" says how it is reached: `internal` is
`envoy-internal` (LAN only), `public` is `envoy-external` (through the
[public edge](network/public-edge.md)). Hostnames are under `greyrock.io` unless shown.

Platform namespaces (`kube-system`, `flux-system`, `cert-manager`, `external-secrets`,
`database`, `miroir-system`, `system`, `security`, `crowdsec`, `kguardian`, `renovate`) are
described in [Kubernetes platform](platform.md); `observability` in [Monitoring](monitoring/README.md).

Public routes outside the tables below: `idm` (Kanidm), `crowdsec-lapi` (for `public-edge` and
`fluxer`), `flux-webhook` (GitHub to Flux), `kromgo` (README badges), `gatus` and `status`
(the cluster status page), and `status.cadshosting.com` (gatus-cadshosting).

To add an application, follow the [add-app skill](../.agents/skills/add-app/SKILL.md).

## ai

Agents and the tools they use. Agent Gateway is the single entry point for models and MCP
servers.

| App                  | What it is                                                                                  | Hostname / gateway                   |
| -------------------- | ------------------------------------------------------------------------------------------- | ------------------------------------ |
| `agentgateway`       | Gateway for LLM providers and MCP servers; agents reach every model and tool through it     | `agentgateway`, internal             |
| `cliproxyapi`        | Exposes subscription-based model access (ChatGPT/Codex) as an API for Agent Gateway         | none                                 |
| `hermes`             | Hermes Agent: the in-cluster agent, including the renovate-steward cron job. [README](../kubernetes/apps/ai/hermes/README.md) | `hermes`, `hermes-dash`, internal |
| `flux-mcp`           | MCP server for Flux and Kubernetes                                                          | none                                 |
| `kubectl-mcp`        | MCP server for kubectl                                                                      | none                                 |
| `kubesearch-mcp`     | MCP server for kubesearch (other home-ops repositories' HelmReleases)                      | none                                 |
| `home-assistant-mcp` | MCP server for Home Assistant                                                               | none                                 |
| `mikrotik-mcp`       | MCP server for the MikroTik router and switches                                             | none                                 |
| `netbox-mcp`         | MCP server for NetBox                                                                       | none                                 |

## dev

| App              | What it is                                                         | Hostname / gateway   |
| ---------------- | ------------------------------------------------------------------ | -------------------- |
| `forgejo`        | Git forge hosting this repository; CloudNativePG and Valkey        | none yet (see below) |
| `forgejo-oauth2` | Kanidm's OAuth2 client for Forgejo (see below)                     | none                 |
| `kritika`        | AI code review for Forgejo pull requests; review runners in gVisor | `kritika`, internal  |

Forgejo is coming back from the NixOS host `forge` (step 6 of the [plan](plan.md)). The cluster
instance is restored from its backups of 2026-12-11 and waits in its first init container while
forge's database and repositories are copied in; `git.greyrock.io` stays on `forge` until the
cutover. Its Actions runner was on `builder`, which became dns-01; it has none until the runner
returns to the cluster (step 7). `forgejo-oauth2` holds Kanidm's OAuth2 client for Forgejo, whose
client ID and secret are also kept in Forgejo's own database; it must not be recreated, so Flux
never prunes it.

## downloads

| App          | What it is                                       | Hostname / gateway         |
| ------------ | ------------------------------------------------ | -------------------------- |
| `prowlarr`   | Indexer manager for the *arr apps                | `prowlarr`, internal       |
| `radarr`     | Movies                                           | `radarr`, internal         |
| `sonarr`     | TV shows                                         | `sonarr`, internal         |
| `recyclarr`  | Syncs quality profiles into Radarr and Sonarr    | none                       |
| `sabnzbd`    | Usenet downloader                                | `sabnzbd`, internal        |
| `shelfmark`  | Book search and download                         | `shelfmark`, internal      |

Media and downloads are on NFS from `nas`; these apps scale to zero while NFS is down
(zeroscaler).

## media

| App                  | What it is                                                         | Hostname / gateway                   |
| -------------------- | ------------------------------------------------------------------ | ------------------------------------ |
| `plex`               | Media server; also on its own load balancer `10.1.25.63`           | `plex`, public                       |
| `jellyfin`           | Media server; also on its own load balancer `10.1.25.62`           | `jellyfin`, internal                 |
| `seerr`              | Media requests                                                     | `requests`, public                   |
| `audiobookshelf`     | Audiobooks and podcasts                                            | `audiobookshelf`, internal           |
| `bookboss`           | E-book library with import folder and Hardcover metadata           | `bookboss`, internal                 |
| `bookorbit`          | E-book library with import dock; CloudNativePG                     | `bookorbit`, internal                |
| `bindery`            | Book search and download into the BookOrbit library                | `bindery`, internal                  |
| `maintainerr`        | Rules to clean up unwatched media                                  | `maintainerr`, internal              |
| `miru`               | Plex and Jellyfin playback history and stats; CloudNativePG        | `miru`, internal                     |
| `watchstate`         | Syncs watch state between media servers                            | `watchstate`, internal               |
| `posteryard`         | Poster management for the Jellyfin libraries                       | none                                 |
| `posteryard-plex`    | Poster management for the Plex libraries                           | none                                 |
| `plex-image-cleanup` | Removes unused images from Plex's metadata                         | none                                 |

## home-automation

Home Assistant itself runs outside the cluster; see the [Home Assistant docs](README.md#9-home-assistant).

| App        | What it is                                                                 | Hostname / gateway        |
| ---------- | -------------------------------------------------------------------------- | ------------------------- |
| `scrypted` | NVR for the cameras; detection on a Mac mini worker. [README](../kubernetes/apps/home-automation/scrypted/README.md) | `scrypted`, internal |
| `bambuddy` | Bambu Lab 3D printer management                                            | `bambuddy`, internal      |

Both attach to a VLAN directly through Multus.

## selfhosted

| App            | What it is                                       | Hostname / gateway                          |
| -------------- | ------------------------------------------------ | ------------------------------------------- |
| `actual`       | Budgeting                                        | `actual`, internal                          |
| `atuin`        | Shell history sync                               | `atuin`, internal                           |
| `it-tools`     | Developer utilities                              | `it-tools`, internal                        |
| `karakeep`     | Bookmarks                                        | `karakeep`, internal                        |
| `manyfold`     | 3D model library                                 | `manyfold`, internal                        |
| `miniflux`     | RSS reader; CloudNativePG                        | `miniflux`, internal                        |
| `paperless`    | Document management; documents on NFS            | `paperless`, internal                       |
| `searxng`      | Metasearch                                       | `search`, internal                          |
| `thelounge`    | IRC client                                       | `thelounge`, internal                       |
| `trusttracker` | Static site                                      | `trusttracker.cadshosting.com`, public      |

## network

| App                         | What it is                                                                  | Hostname / gateway          |
| --------------------------- | --------------------------------------------------------------------------- | --------------------------- |
| `envoy-gateway`             | The `envoy-internal` and `envoy-external` gateways ([platform](platform.md#gateways-and-routes)) | `ingress-int`, `ingress-ext` |
| `external-dns`              | Publishes route names to Technitium and Cloudflare                          | none                        |
| `multus`                    | Extra VLAN interfaces for pods                                              | none                        |
| `netbox`                    | Network source of truth ([NetBox](network/netbox.md)); CloudNativePG        | `netbox`, internal          |
| `netbox-inbound`            | Hourly sync from the devices into NetBox                                    | none                        |
| `unimus`                    | Network device configuration backups; CloudNativePG                         | `unimus`, internal          |
| `unleashed-voucher-manager` | Guest Wi-Fi voucher portal, the only internal route guests can reach        | `voucher`, internal         |
| `echo-server`               | Test endpoint                                                               | `echo-server`, internal     |
| `internal-greyrock-io-cert` | The `*.internal.greyrock.io` certificate                                    | none                        |
| `*-cert-updater-*`          | CronJobs that push that certificate to BMCs, cameras, the doorbell, JetKVM, the printer and the Wi-Fi controller | none |
