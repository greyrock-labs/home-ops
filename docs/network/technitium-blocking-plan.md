# Plan: replace AdGuard Home with Technitium's Advanced Blocking

Status: cutover done 2026-12-05 (Phases 1-3); Phase 4 open.

Goal: clients query Technitium directly; Advanced Blocking does the filtering and DNS
Rebinding Protection replaces HaGeZi's rebind list. `03-adguard-home` (both hosts) and
`04-adguard-home-sync` go away. Technitium's v14 clustering syncs apps and their config
from hobnob to gabble, so nothing replaces the sync.

Accepted losses: SafeSearch for Guest (Technitium has none, and the cache is shared, so
it cannot be per subnet); client names in the query log (Technitium logs the client IP only;
names appear in the dashboard's Top Clients, which does reverse lookups).

## Design

### Addresses

Technitium adds the AdGuard address to its DNS local endpoints: `10.1.20.23:53` on hobnob,
`10.1.20.25:53` on gabble, alongside `.27`/`.28`. Kea's DNS option, the router's `adguard`
address list, the `dns: force … to adguard` dstnat rules and the hosts' own resolvers all
keep pointing at .23/.25, so nothing outside the NUCs changes at cutover. Traefik keeps 80/443
on the first address; only port 53 moves.

The second address (.27/.28) stays: the cluster, zone transfers and the console use it.

### Groups (`networkGroupMap`, longest prefix wins)

| Network                                    | Group        | Today in AdGuard                       |
| ------------------------------------------ | ------------ | -------------------------------------- |
| 10.1.10.0/24, 10.1.50.0/24, 10.1.60.0/24   | `filtered`   | global blocklists                      |
| 10.255.0.1/32 (router transit)             | `filtered`   | global blocklists                      |
| 10.1.20.0/24, 10.1.30.0/24, 10.1.99.0/24   | `unfiltered` | `@@\|\|*^$client=…,important`          |
| 192.168.23.0/24                            | `guest`      | `Guest` client: filtering off, parental on |
| 172.16.0.0/12, 127.0.0.0/8, ::1/128        | `unfiltered` | (local containers and the host)        |
| 0.0.0.0/0, [::]/0                          | `filtered`   | global blocklists                      |

10.255.0.1/32: the router's `dns: masquerade lan redirect to adguard` rules make VLAN 10
queries from hard-coded resolvers arrive from its transit address to office-crs309. The
default route would catch it; the entry records the intent.

172.16.0.0/12: each node's local AdGuard (and any other container on the NUC) reaches
Technitium from its Docker bridge address (172.19.0.x), not the host's. Without this entry
Phase 1 would have filtered every client through the local AdGuard.

### Advanced Blocking config (hobnob; synced to gabble)

```json
{
  "enableBlocking": true,
  "blockingAnswerTtl": 120,
  "blockListUrlUpdateIntervalHours": 24,
  "localEndPointGroupMap": {},
  "networkGroupMap": {
    "0.0.0.0/0": "filtered",
    "[::]/0": "filtered",
    "10.1.10.0/24": "filtered",
    "10.1.50.0/24": "filtered",
    "10.1.60.0/24": "filtered",
    "10.255.0.1/32": "filtered",
    "10.1.20.0/24": "unfiltered",
    "10.1.30.0/24": "unfiltered",
    "10.1.99.0/24": "unfiltered",
    "172.16.0.0/12": "unfiltered",
    "127.0.0.0/8": "unfiltered",
    "::1/128": "unfiltered",
    "192.168.23.0/24": "guest"
  },
  "groups": [
    {
      "name": "filtered",
      "enableBlocking": true,
      "allowTxtBlockingReport": true,
      "blockAsNxDomain": true,
      "blockingAddresses": ["0.0.0.0", "::"],
      "allowed": ["mask-api.icloud.com", "tailscale.com", "greyrock.io"],
      "blocked": [],
      "allowListUrls": [],
      "blockListUrls": [
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/pro.plus-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/tif-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/doh-vpn-proxy-bypass-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.amazon-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.apple-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.huawei-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.lgwebos-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.oppo-realme-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.roku-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.samsung-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.tiktok-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.vivo-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.winoffice-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/native.xiaomi-onlydomains.txt",
        "https://cdn.jsdelivr.net/gh/hagezi/nrd@latest/domains/dga7.txt",
        "https://raw.githubusercontent.com/ShadowWhisperer/BlockLists/master/Lists/Typo",
        "https://raw.githubusercontent.com/StevenBlack/hosts/master/alternates/fakenews-only/hosts"
      ],
      "allowedRegex": [],
      "blockedRegex": [],
      "regexAllowListUrls": [],
      "regexBlockListUrls": [],
      "adblockListUrls": []
    },
    {
      "name": "guest",
      "enableBlocking": true,
      "allowTxtBlockingReport": true,
      "blockAsNxDomain": true,
      "blockingAddresses": ["0.0.0.0", "::"],
      "allowed": [],
      "blocked": [],
      "allowListUrls": [],
      "blockListUrls": [
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/nsfw-onlydomains.txt"
      ],
      "allowedRegex": [],
      "blockedRegex": [],
      "regexAllowListUrls": [],
      "regexBlockListUrls": [],
      "adblockListUrls": []
    },
    {
      "name": "unfiltered",
      "enableBlocking": false
      (plus the same empty field set as the other groups)
    }
  ]
}
```

Every URL returned 200 on 2026-12-05. Settings > Blocking (the built-in blocking) has no
lists.

Both apps start enabled with their sample configs (which would block everything), so they
were installed by uploading the store zip with `dnsApp.config` replaced by these configs.

### DNS Rebinding Protection config

- `enableProtection`: true
- `bypassNetworks`: 10.1.20.0/24, 10.1.30.0/24, 10.1.99.0/24 (unprotected today too,
  through the `important` exceptions), 172.16.0.0/12, 127.0.0.0/8, ::1/128. Guest gains protection, which it lacks today; harmless.
- `privateNetworks`: the app's default.
- `privateDomains`: `home.arpa`, `greyrock.io` (our names and external-dns's answer
  with private addresses), `plex.direct`, `ipv4only.arpa`. The rest of HaGeZi's allow list
  is router-vendor names we do not use.

### Query logs

Query Logs (Sqlite) app, already installed, `maxLogDays` 90 (set 2026-12-05; AdGuard kept 90). Each node logs its
own queries; the dashboard aggregates with the Cluster view.

## No Touch ID while remote

- Secrets: `op-sa` only (`op://Docker/Technitium/password` for the API). No plain `op`.
- No SSH to the NUCs (1Password agent). Everything goes through the Technitium API,
  doco-cd and the router MCP.
- Git: `git push` to Forgejo over SSH needs Touch ID. While remote, push over HTTPS with
  tea's stored token, or wait until Todd is back. Check this before Phase 2.
- Deleting `Docker/AdGuard Home` in 1Password needs plain `op`: left for when Todd is back.

## Phases

### Phase 1: prepare (no client impact)

All of AdGuard's upstream queries reach Technitium from 10.1.20.23/.25, which map to
`unfiltered` and are bypassed by rebinding protection, so installing the apps changes no
answer.

- [x] Check the dashboard's Top Clients (Cluster view) shows only .23/.25 (and other VLAN 20
      hosts), confirming the assumption above.
      Result: also 172.19.0.3/.4 (local AdGuards via the bridge); added 172.16.0.0/12.
- [x] Install Advanced Blocking, DNS Rebinding Protection and Query Logs (Sqlite) on hobnob
      with the configs above; confirm they appear on gabble.
      Result: Advanced Blocking 11.2.1, Rebinding Protection 5.0; same apps and config on gabble.
- [x] Confirm the block lists loaded (the app's log on each node lists each URL and count).
      Result: all 18 read on hobnob (Pro++ 250k, TIF 875k, DGA7 638k, NSFW 103k, …); 0 blocked
      queries from the AdGuards afterwards.
- [x] Test with a temporary `networkGroupMap` entry for one VLAN 20 test source /32 → `filtered`,
      then `guest`: from that source, `dig @10.1.20.27` a Pro++ name (NXDOMAIN), its TXT
      (blocking report names the group), `mask-api.icloud.com`, `tailscale.com` and
      `controlplane.tailscale.com` (resolve; Tailscale is in use and the bypass list blocks it),
      an internal name (resolves), a public name answering a private IP (empty, rebinding).
      Remove the entry afterwards.
      Result: from 10.1.10.79 (VLAN 10 reaches .27/.28 directly via office-crs309): filtered
      blocks doubleclick.net (TXT `group=filtered`), resolves tailscale.com, its controlplane,
      mask-api.icloud.com and internal names; nip.io private answer stripped, plex.direct
      kept. Temporary /32: guest blocks NSFW only, unfiltered blocks nothing. Removed.
- [x] Review Technitium's QPM rate limiting (AdGuard: 20 queries/s per /24 today) so the
      router's /32, which carries every redirected VLAN 10 query, is not throttled.
      Result: 600/min per /32, 6000/min per /24, 5-minute sample. Busiest client ~45k/day
      (~31/min), router ~19.5k/day: far under. No change.

### Phase 2: gabble

Clients have both servers, so they fall back to hobnob while gabble switches.

- [x] PR: remove `docker/gabble/03-adguard-home`. Merge; doco-cd removes the stack
      (`auto_discovery.delete: true`). Confirm the container is gone.
      Result: #1192 merged. doco-cd refused ("keeping obsolete stack": the stack's deploy label was a commit erased by the 2026-12-04 history purge); stack taken down by hand.
- [x] Technitium API, node gabble: DNS Server Local End Points = `10.1.20.28:53`,
      `10.1.20.25:53`.
      Result: set; .25 answering.
- [x] Verify from a VLAN 10 client: `dig @10.1.20.25` blocked name (NXDOMAIN, TXT says
      `filtered`), internal name, public name; Top Clients shows real client addresses.
      Result: doubleclick.net NXDOMAIN over UDP and TCP, TXT `group=filtered`; internal names and controlplane.tailscale.com resolve.
- [x] Verify from a guest client (or wait for guest traffic in gabble's query log).
      Result: no guest clients in the last 500 queries on 2026-12-05; the guest group passed the Phase 1 /32 test.

### Phase 3: hobnob

hobnob takes every redirected query, so hard-coded-resolver clients have no DNS for the
minute between the stack stopping and Technitium binding .23.

- [x] PR: remove `docker/hobnob/03-adguard-home` and `04-adguard-home-sync`, and the
      `ADGUARD_HOME_*` secrets from `docker/hobnob/.doco-cd.yaml`. Merge; confirm both
      containers are gone.
      Result: #1196 merged; doco-cd refused for the same stale label. The stale stacks (hobnob 02-technitium, gabble 01-traefik and 02-technitium) were taken down keeping volumes and redeployed by doco-cd at f0dc296f; the AdGuard stacks taken down.
- [x] Technitium API, node hobnob: DNS Server Local End Points = `10.1.20.27:53`,
      `10.1.20.23:53`.
      Result: set; .23 answering.
- [x] Verify as in Phase 2 against 10.1.20.23, plus a redirected query
      (`dig @1.1.1.1` from VLAN 10: answered via the router, group `filtered`).
      Result: filtered on UDP and TCP; `dig @1.1.1.1` (redirected via the router) answered with `group=filtered`.

### Phase 4: clean up

- [ ] Delete the hand-made `adguard-hobnob`/`adguard-gabble` records in Technitium.
- [ ] Delete the AdGuard volumes `03-adguard-home_conf` and `03-adguard-home_work` on
      hobnob and gabble (no rollback).
- [ ] Retire 10.1.20.27/.28: move the cluster link, source addresses, console, dns-sync
      listener and firewall rules to .23/.25, then remove the addresses from the hosts
      (Ansible), NetBox and DNS. Steps written out for review first.
- [ ] Router: propose renaming the `adguard` address list and the `dns … adguard` rule
      comments (cosmetic; wait for go).
- [ ] Docs, same PR: `docker/hobnob/README.md` (three addresses, stacks, replace
      "After AdGuard Home first starts" with a blocking section from this plan),
      `docs/network/router-baseline.md`, `wifi-baseline.md`, `switch-baseline.md`, and the
      address comment in `ansible/dns/playbook.yaml`. Grep `-i adguard` until only the router
      object names remain (or none, after the rename). Delete this plan or fold it in.
- [ ] Todd, when back: delete `Docker/AdGuard Home` in 1Password.
