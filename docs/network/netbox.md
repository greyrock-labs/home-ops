# NetBox

NetBox (`https://netbox.greyrock.io`, `kubernetes/apps/network/netbox/`) is the source of truth
for the home network: sites, devices, interfaces, cables, VLANs, prefixes, IP addresses, DNS
names and DHCP reservations. Signing in goes through Kanidm.

The device configuration is still made on the devices themselves. NetBox is kept in step with
them in two ways: by hand in the same task as every change, and by three automatic syncs, each
of which owns a defined set of fields and leaves everything else alone.

## What flows where

```text
               ┌──────────── kea-sync (dns-01, dns-02) ────────────► Kea DHCP reservations
NetBox ────────┤
               └──────────── dns-sync (dns-01) ─────────────────────► Technitium A/AAAA, CNAME + PTR
   ▲
   └──────────── netbox-inbound (cluster CronJob, hourly) ◄────────── routers, switches, APs
```

| Sync             | Direction             | Owns                                                                  | Details                                              |
| ---------------- | --------------------- | --------------------------------------------------------------------- | ---------------------------------------------------- |
| kea-sync         | NetBox → Kea          | DHCP reservations: IP addresses tagged `dhcp-reservation`             | [DNS and DHCP](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/dns-dhcp.md#kea) |
| dns-sync         | NetBox → Technitium   | Records in `internal.greyrock.io`, `greyrock.io` and the reverse zones carrying the comment `netbox`: addresses' `dns_name`s and services' CNAMEs | [DNS and DHCP](https://git.greyrock.io/greyrock-labs/nix-config/src/branch/main/docs/dns-dhcp.md#dns-from-netbox-dns-sync) |
| netbox-inbound   | Devices → NetBox      | Serials, firmware, interfaces and their VLANs, static addresses, wireless LANs; objects tagged `netbox-inbound` | `kubernetes/apps/network/netbox-inbound/` |

kea-sync and dns-sync run at startup, every 15 minutes, and on NetBox's signed webhook, so an
edit in NetBox reaches Kea and Technitium within seconds. netbox-inbound runs at 17 minutes past
every hour; it never deletes anything and never touches DNS names, reservations or cables.

Before deciding that a sync is broken, compare the time of the change with its last and next
run.

## What is entered by hand

Everything the syncs do not own, in the same task as the change on the device:

- **DHCP reservations:** an IP address (`address/24`) with `dns_name` set, tag
  `dhcp-reservation`, the lease comment as its description, and
  `MAC <mac>; DHCP server <dhcp-vlanNN>` in its comments. Reservations exist only in NetBox;
  Kea configuration and MAC addresses are never committed to this repository.
- **DNS names** for anything on `internal.greyrock.io`: the `dns_name` of its IP address. Names
  of virtual hosts on the NixOS hosts are services written by nix-config's CI, not by hand.
- **New devices, cables, VLANs and prefixes.**

## For agents

Use the `netbox_*` MCP tools (through Agent Gateway) to read and change NetBox. Each integration
has its own NetBox token; do not reuse one integration's token for another.
