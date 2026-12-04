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

## After Technitium first starts

Its DNS service listens on every address by default and cannot be set from the environment.
In **Settings > General > DNS Server Local End Points**, replace the defaults with the
Technitium address only (`10.1.20.27:53` on hobnob, `10.1.20.28:53` on gabble) and save.
This must be done before AdGuard Home is deployed on the host.

## Firewall

The playbook opens SSH, DNS and DHCPv6 in the public zone, and Technitium's HTTPS API
(53443) only to the other node's two addresses, for clustering. Traefik's 80/443 are
published by Docker.
