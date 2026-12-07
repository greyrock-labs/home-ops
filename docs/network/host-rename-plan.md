# Host rename plan

The whimsical host names have become hard to keep straight. Every host gets a name that says
what it is: the job, plus a number where there is more than one.

## Names

| Now        | Machine name                         | Service names (`*.greyrock.io`)                 |
| ---------- | ------------------------------------ | ----------------------------------------------- |
| natter     | `resolver-01.vps.greyrock.io`        | `resolver-01` (Technitium), `status-resolver-01` (Gatus) |
| blather    | `resolver-02.vps.greyrock.io`        | `resolver-02` (Technitium), `status-resolver-02` (Gatus) |
| gallivant  | `tailscale-exit-01.internal.greyrock.io` |                                             |
| hullabaloo | `fluxer.vps.greyrock.io`             |                                                 |
| skedaddle  | `public-edge.vps.greyrock.io`        | `status-public-edge` (Gatus), `public-edge-doco-cd` |
| hobnob     | `dns-01.internal.greyrock.io`        | `dns-01` (Technitium), `kea-sync-01`, `dns-sync` |
| gabble     | `dns-02.internal.greyrock.io`        | `dns-02` (Technitium), `kea-sync-02`            |
| codswallop | `nas.internal.greyrock.io`           |                                                 |
| kerfuffle  | `k8s-01.internal.greyrock.io`        | (`k8s` stays the cluster VIP)                   |

`kvm-<host>` follows its host (`kvm-dns-01`, `kvm-nas`, …). Network gear, `time1`–`time4` and
`homeassistant` keep their names.

## Rules

- `internal.greyrock.io` holds devices only (NetBox → dns-sync). Service names live in
  `greyrock.io`: dexd writes them to home Technitium only, never to Cloudflare.
- VPS machine names live in public `vps.greyrock.io` (the Cloudflare DNSEndpoint).
- No aliases: each old name stops working the moment its host switches. Everything that
  refers to it (repo, NetBox, Technitium, 1Password item and field names, CrowdSec
  registrations, router comments, SSH config, Tailscale, Safari bookmarks) changes in the same
  step, and a grep for the old name comes back empty before the step is done.
- One host per step, in the order below, one PR each; the next step starts only when Todd
  says so.

## Approaches considered

- One host at a time (chosen): small PRs, problems stay with one host, nothing half-renamed.
- Everything at once: one switch-over, but any failure means searching nine hosts and rolling
  back all of them.
- By kind of change (all DNS, then all routes, …): every host half-renamed for days.

## Order

1. [x] natter, blather → resolver-01, resolver-02
   - Result (2026-12-07): done in #1245 plus live steps. Router interfaces, comments and peer
     endpoints renamed (tunnels never dropped); playbook run; CrowdSec machines `resolver-01/02`
     and bouncers `resolver_01/02` registered, old ones deleted; old dexd records removed, new
     ones in `greyrock.io`; NetBox, 1Password, `known_hosts` and Safari updated. All DNS probes
     and both resolvers' Gatus green, no alerts, no `natter`/`blather` left outside the plans.
     Technitium's server name and the apt timers wait for the next playbook run (#1246).
2. [x] gallivant → tailscale-exit-01
   - Result (2026-12-07): done in #1246 plus live steps. NetBox dns_names (dns-sync swapped the
     records), 1Password `tailscale-exit-01-password`, playbook run (hostname, doco-cd path),
     Tailscale machine `tailscale-exit-01` online with its 7 routes, Prometheus scraping both
     exporters under the new name, office-c08pf port names saved, `known_hosts` and Safari
     updated. No `gallivant` left outside this plan.
3. [x] hullabaloo → fluxer
   - Result (2026-12-07): done in #1247 plus live steps. Public names `fluxer.vps.greyrock.io` and
     `fluxer-doco-cd.greyrock.io` (`fluxer.cadshosting.com` never dropped); CrowdSec fields
     renamed, machine and bouncer `fluxer` checking in, `hullabaloo` entries deleted; playbook
     run (hostname, doco-cd path); `known_hosts` swapped. No `hullabaloo` left outside the plans.
4. [x] skedaddle → public-edge (the home WAN name `public-edge.greyrock.io` → `home-wan.greyrock.io`)
   - Result (2026-12-07): done in #1248 plus live steps. New public names live, old ones gone;
     1Password items and CrowdSec/Gatus fields renamed (`public_edge_gatus_hostname` =
     `status-public-edge.greyrock.io`); CrowdSec machine `public-edge` and bouncer `public_edge`
     checking in, 13 old `skedaddle` entries deleted; playbook run (hostname, tunnel endpoint
     `home-wan`, doco-cd path); router and NetBox labels renamed; `known_hosts` and SSH config
     updated. Tunnel up, status page, Fluxer and the heartbeat stayed green throughout.
5. [x] hobnob, gabble → dns-01, dns-02
   - Result (2026-12-07): done in #1251 plus live steps. Technitium cluster rebuilt (backups first;
     gabble left, cluster deleted, server domains set, re-initialised on dns-01 with the same five
     catalog zones, dns-02 rejoined): nodes `dns-01/dns-02.dns.internal.greyrock.io`. Services
     moved to `greyrock.io` (`dns-0x`, `dns-0x-dns-sync`, `dns-0x-kea-sync`); old dexd and cluster
     records deleted; Kea HA peers renamed; NetBox IPs, webhooks and switch ports, office-c08pf
     port names, router comments, 1Password Technitium URLs, `known_hosts`, Safari renamed.
     CoreDNS cached the not-yet-created names and had to be restarted (externaldns-technitium
     crash-looped and the public-edge heartbeat failed for ~25 min until then).

6. [x] codswallop → nas
   - Result (2026-12-07): done in #1253 plus live steps. NetBox names first, then merge, so the nine
     NFS apps restarted straight onto `nas.internal.greyrock.io` (all Running). TrueNAS hostname
     set via `network.configuration.update`; playbook re-pointed doco-cd; switch ports, router BGP
     connection `frr-nas-transit` (rename kept the session up), 1Password `nas-password`,
     `known_hosts`/SSH config and Safari renamed. Also moved the three c08zp switches'
     `known_hosts` entries from short names to FQDNs.

7. [ ] kerfuffle → k8s-01 (Kubernetes node name; its own design before starting)
   - Deferred (2026-12-07, Todd's call): kerfuffle keeps its name until a rebuild or migration.
     The node name is pinned into 61 PersistentVolumes (59 `miroir-local` volumes with
     `miroir.home-operations.com/node=kerfuffle`, 2 NVR volumes with `kubernetes.io/hostname`).
     PV node affinity is immutable, so a Talos hostname change means recreating and re-binding
     every volume (full app outage); the MiroirNode name, the etcd member and the old Node object
     also follow. A full rename needs its own design and runbook first.


## Step 1: natter, blather

Checked before starting:

- [x] external-dns (technitium) leaves records it doesn't own in `greyrock.io` alone, and
  dexd can be given access to that zone without access to the external-dns records.
  - Result (2026-12-07): dexd already has View/Modify/Delete on `greyrock.io` (codswallop's
    apps). external-dns is `policy: sync` but owns only records with its TXT registry
    (`txtOwnerId: main`, prefix `k8s.main.`); dexd skips names it does not own. No record
    named `resolver-*`, `status-resolver-*`, `dns-0*` or `vps` exists yet.

Changes, in one PR plus the live steps:

- Repo: `docker/natter` → `docker/resolver-01` (and blather), `.doco-cd.yaml` paths and op
  references, CrowdSec `AGENT_USERNAME`, Technitium `DNS_SERVER_DOMAIN`, Traefik routes and a
  `*.greyrock.io` certificate, dexd zone `greyrock.io` and `TXT_OWNER`, Gatus alert text,
  Ansible inventory host names and `ansible_host`, DNSEndpoint names, blackbox probe `host`
  labels and alert text, skedaddle Gatus open-resolver checks, cluster Gatus vps checks,
  cluster CrowdSec secret keys, docs.
- 1Password: rename `Natter/Blather - Wireguard - MikroTik`, `Technitium - natter/blather`,
  and the CrowdSec fields `bouncer_key_*` and `*_machine_password`.
- Router: rename `wg-natter`/`wg-blather` and the firewall rule comments; update NetBox.
- On each VPS: run the playbook (sets the hostname; the RackNerd panel name, which Todd
  changes, also applies on reboot, so the two must match), re-register CrowdSec under the new name,
  remove the old dexd records.
- Old `natter`/`blather` public records removed; Safari bookmarks updated with Safari closed.

Check: both tunnels up, probes and Gatus green, the four new URLs load, and
`grep -rni 'natter\|blather'` returns only this plan.

## Follow-ups

- [x] The resolvers' tunnels work the other way round from public-edge's: the router dials each
  VPS. Make them like public-edge (each VPS dials `home-wan.greyrock.io`, the router listens on
  51831/51832 with no endpoint).
  - Result (2026-12-07): #1256 plus live steps. Both VPSs dial `home-wan.greyrock.io:51831/51832`,
    UFW 51820 closed, router peers without endpoints; each WAN input rule accepts only its VPS's
    IP on its own port (public-edge 51822 too). Tunnels handshaking, resolvers answering.
- [x] Point NTP on the ICX switches at IP addresses instead of names.
  - Result (2026-12-07): all six ICX switches use 10.1.20.16-19, saved; five synchronized,
    office-c08zp re-syncing from all four. `gen_icx.py` and switch-baseline updated.
- [ ] Restart CoreDNS (or wait 30 min) after any rename that creates new `greyrock.io` names the
  cluster looked up before they existed.
