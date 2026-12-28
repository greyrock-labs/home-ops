# Home Ops documentation

The way in to everything in this repository and the infrastructure it runs. Sections are in
reading order: each one assumes the ones above it.

Repository policy for people and agents is in [AGENTS.md](../AGENTS.md). Notes for a single
application live next to that application's configuration and are linked from here.

## 1. Overview

[Overview](overview.md): what runs where: the house network, the Kubernetes cluster, the NixOS hosts,
and how a change in this repository reaches each of them.

## 2. Network

The physical and logical network everything else sits on.

- [Router baseline](network/router-baseline.md): `office-gw` (RB5009), VLANs and routing
- [Switch baseline](network/switch-baseline.md): Ruckus ICX8200 and MikroTik CRS309
- [Wi-Fi baseline](network/wifi-baseline.md): Ruckus Unleashed
- [Network build generators](network/tools/README.md) and the [office L3 routing](network/tools/l3/README.md)
- [DNS and DHCP](network/dns-dhcp.md): dns-01 and dns-02 (Technitium and Kea, NixOS)
- [NetBox](network/netbox.md): the source of truth, and the syncs to Kea, Technitium and back from the devices

## 3. Public edge and certificates

How traffic from the internet reaches the house, and how devices get trusted certificates.

- [Public edge](network/public-edge.md): `public-edge` VPS, WireGuard tunnel, `envoy-external`,
  [CrowdSec](network/public-edge.md#crowdsec) (including [adding a host](network/public-edge.md#adding-a-host))
- [Upstream DNS](network/upstream-dns.md): `resolver-01` and `resolver-02` VPS resolvers behind home Technitium, over WireGuard
- Device certificate updaters, which push the `*.internal.greyrock.io` certificate to hardware:
  [ASRock BMC](bmc-cert-updater-asrock/design.md),
  [SuperMicro BMC](bmc-cert-updater-supermicro/design.md),
  [Hikvision cameras](camera-cert-updater-hikvision/design.md),
  [Brother printer](printer-cert-updater-brother/design.md),
  [MikroTik router](router-cert-updater-mikrotik/design.md),
  [Ruckus Wi-Fi](wifi-cert-updater-ruckus/design.md)

## 4. Kubernetes platform

[Kubernetes platform](platform.md): Talos (`kubernetes/talos/`), bootstrap (`kubernetes/bootstrap/`), Flux
(`kubernetes/flux/cluster/`), Cilium, Envoy Gateway, cert-manager, External Secrets with
OpenBao, CloudNativePG, and the shared components in `kubernetes/components/`.

## 5. Storage and backups

- [Storage and backups](backups/README.md): where data lives, volume and database backups, the offsite copy
- NAS: [NAS drive inventory](nas/drive-inventory.md)
- [Restoring from the Cloudflare R2 offsite copy](backups/restore-from-r2.md)

## 6. Monitoring and alerting

- [Monitoring](monitoring/README.md): metrics, dashboards, logs and health checks
- [Alerting](monitoring/alerting.md): every sender and how alerts reach Pushover
- [Syslog](network/syslog.md): network gear logging to VictoriaLogs

## 7. Applications

- [Application catalog](apps.md): every app by namespace, with hostnames and how each is reached
- [Hermes](../kubernetes/apps/ai/hermes/README.md) and its
  [model routing](../kubernetes/apps/ai/hermes/model-routing.md)
- [Scrypted NVR](../kubernetes/apps/home-automation/scrypted/README.md)
- [Forgejo runner](../kubernetes/apps/forgejo-runner/README.md)
- [GitHub Actions runner for nix-config](../kubernetes/apps/actions-runner-system/README.md)

## 8. NixOS hosts

- [nas](nas/README.md): storage, NFS, S3, OpenBao, registry

nas, tailscale-exit-01, the Tailscale subnet router and exit node, dns-01 and dns-02 ([DNS and DHCP](network/dns-dhcp.md)), public-edge, the public edge VPS ([Public edge](network/public-edge.md)), and fluxer, the VPS running Fluxer ([Fluxer](fluxer.md)), are NixOS hosts configured in
[nix-config](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/servers/README.md).

## 9. Home Assistant

- [HVAC](homeassistant/hvac-design.md)
- [Lighting](homeassistant/lighting.md)
- [Wall display](homeassistant/kiosk/README.md)
- [Config snapshots](homeassistant/ha-config/README.md)

## 10. Runbooks

[Runbooks](runbooks.md): rebuilding from the offsite copy or a bare cluster, Talos and
Kubernetes upgrades, unsticking Flux, snapshots, restoring one app's volume, new databases, and rebuilding a NixOS host.

## 11. Working in this repository

How changes move from a branch to running infrastructure, and what is expected of anyone,
person or agent, making them.

- [How things operate](operations.md): branches and PRs on Forgejo, AI review, merge is deploy
  (Flux for `kubernetes/`, comin for the NixOS hosts), Renovate, and what to
  do when a deploy is stuck
- [Moving to GitHub](github-migration/plan.md): the plan for leaving Forgejo, and the [cleanup list](github-migration/cleanup.md)
- [OpenBao](../scripts/openbao/README.md): where every machine reads its secrets, the design,
  the break-glass items and the tooling
- [AGENTS.md](../AGENTS.md): repository policy, including how agents are expected to work
- Skills: [add an app](../.agents/skills/add-app/SKILL.md),
  [review a Renovate update](../.agents/skills/renovate-review/SKILL.md)
- [Silo branding](branding/silo/README.md): the Grey Rock logos and sign-in image, and the script that draws them
- [Pocket ID branding](branding/pocket-id/README.md): the same for Pocket ID, with the size each image needs
- [OpenSpec](../openspec/README.md): recorded behavior and proposed changes
