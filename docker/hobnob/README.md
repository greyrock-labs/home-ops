# hobnob and gabble

Two Fedora IoT NUCs in VLAN 20 that replace Control D and the RB5009's DNS and DHCP. Both
are configured by `ansible/dns/playbook.yaml` and deploy `docker/hobnob` or `docker/gabble`
with doco-cd. gabble's stacks match hobnob's except for addresses and names.

| Host   | Address    | Technitium address | Role                                  |
| ------ | ---------- | ------------------ | ------------------------------------- |
| hobnob | 10.1.20.23 | 10.1.20.27         | Technitium cluster primary, DHCP      |
| gabble | 10.1.20.25 | 10.1.20.28         | Technitium cluster secondary          |

Each host has two addresses so AdGuard Home and Technitium can both use port 53: AdGuard Home
on the first, Technitium on the second.

## Stacks

- `01-traefik`: `*.internal.greyrock.io` from Let's Encrypt through Cloudflare DNS
  (`op://Docker/Cloudflare - Traefik`), listening on the host's first address. Routes
  `technitium-<host>.internal.greyrock.io` to the Technitium console.
- `02-technitium`: host networking, so hobnob's DHCP server advertises a real address. The
  console listens on the Technitium address only, and the firewall keeps 5380 closed, so it
  is only reachable through Traefik. The admin password is `op://Docker/Technitium`. The
  environment settings apply only on the first start.
- `03-adguard-home`: DNS published on the host's first address; the admin UI is only on the
  `apps` network, reached through Traefik at `adguard-<host>.internal.greyrock.io`. Clients'
  real addresses reach it, because Docker does not rewrite the source of published ports.
- `04-adguard-home-sync` (hobnob only): copies hobnob's AdGuard Home settings to gabble every
  10 minutes, except DHCP and TLS. Make every AdGuard Home change on hobnob; changes made on
  gabble are overwritten. Credentials are `op://Docker/AdGuard Home`.

## After Technitium first starts

Its DNS service listens on every address by default and cannot be set from the environment.
In **Settings > General > DNS Server Local End Points**, replace the defaults with the
Technitium address only (`10.1.20.27:53` on hobnob, `10.1.20.28:53` on gabble) and save.
This must be done before AdGuard Home is deployed on the host.

## After AdGuard Home first starts

The setup wizard is served through Traefik at `https://adguard-<host>.internal.greyrock.io`.
On both hosts:

1. Leave the defaults: admin web interface on all interfaces, port 80 (Traefik routes there),
   and DNS on all interfaces, port 53 (inside the container). Before setup the wizard itself
   is served on 3000: on a fresh install, set the Traefik port label to 3000 until the wizard
   finishes.
2. Create the user from `op://Docker/AdGuard Home`, the same on both hosts.

Then on hobnob only (the sync copies it to gabble), under **Settings > DNS settings**:

- Upstream DNS servers: `10.1.20.27` and `10.1.20.28`, in parallel mode.
- Private reverse DNS servers: the same two, with private reverse DNS enabled, so client names
  show in the query log.

## Firewall

The playbook opens SSH, DNS and DHCPv6 in the public zone, and Technitium's HTTPS API
(53443) only to the other node's two addresses, for clustering. Traefik's 80/443 are
published by Docker.
