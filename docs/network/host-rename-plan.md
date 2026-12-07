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
| skedaddle  | `proxy.vps.greyrock.io`              |                                                 |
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
4. [ ] skedaddle → proxy
5. [ ] hobnob, gabble → dns-01, dns-02
6. [ ] codswallop → nas
7. [ ] kerfuffle → k8s-01 (Kubernetes node name; its own design before starting)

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
