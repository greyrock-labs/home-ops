# Upstream DNS over WireGuard (natter, blather) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Tick each item as soon as it is verified and add a result line under it.

**Goal:** Home Technitium (hobnob, gabble) stops recursing itself and forwards every non-local query over WireGuard to two dedicated VPS resolvers, natter and blather.

**Architecture:** office-gw dials one WireGuard tunnel to each VPS. Each VPS runs Technitium (recursive, no blocklists) bound only to its tunnel address, deployed by doco-cd and bootstrapped by Ansible like hullabaloo. Home Technitium forwards to both tunnel addresses concurrently with no fallback to recursion; capture on the router is unchanged.

**Tech Stack:** RouterOS 7 WireGuard (mikrotik_* MCP tools), Ubuntu 26.04, Ansible, Docker + doco-cd, Technitium DNS 15.x, ufw, CrowdSec, Traefik on hobnob, blackbox-exporter + PrometheusRule, skedaddle Gatus.

**Spec:** the task text agreed in the 2026-12-07 session, captured in "Decisions" below.

## Decisions

| Item | Value |
|---|---|
| VPSs | `natter.greyrock.io`, `blather.greyrock.io`; 2 GB / 2 vCPU plan each; same provider, different data centers; Ubuntu 26.04 |
| Tunnel subnet | `10.254.53.0/24` (NetBox and office-gw: unused; public-edge stays `10.254.45.0/24`) |
| natter tunnel | router `wg-natter` 10.254.53.1/30, natter 10.254.53.2 |
| blather tunnel | router `wg-blather` 10.254.53.5/30, blather 10.254.53.6 |
| WireGuard | VPS listens UDP 51820, interface `wg-home`; router initiates (endpoint `<vps>.greyrock.io:51820`, keepalive 25); VPS has no endpoint; MTU 1420 |
| Allowed home sources | hobnob 10.1.20.23, gabble 10.1.20.25, kerfuffle 10.1.20.10 (cluster pods masquerade to the node address; this is the blackbox probe source) |
| VPS Technitium | DNS on tunnel IP:53 only; console on tunnel IP:5380 only; recursion ACL = the three home sources; DNSSEC validation on; QNAME minimization on; ECS off; query logging off; no blocklists; no DoH/DoT/DoQ; default cache |
| Home Technitium | forwarders 10.254.53.2, 10.254.53.6, UDP, `concurrentForwarding=true`, `forwarderConcurrency=2`, no recursion fallback, serve-stale on, keep blocklists, local zones, DNSSEC validation (all cluster parameters, synced to gabble) |
| Consoles | `technitium-natter.internal.greyrock.io` → 10.254.53.2, `technitium-blather.internal.greyrock.io` → 10.254.53.6: Traefik on each VPS (host network, tunnel IP:443, `*.internal.greyrock.io` via Cloudflare DNS-01) in front of Technitium on 127.0.0.1:5380; reachable from Internal (10.1.10.0/24) through the tunnel |
| SSH | public on 22 with keys + CrowdSec, as on hullabaloo |
| doco-cd polling | `interval: 3600`, same as the other hosts (a restart deploys at once) |
| Not changing | router DNS capture, HA bypass, VLAN 20 non-capture, Traefik ACME resolvers, wg-public-edge |

## Global Constraints

- One step at a time: provision → keys → bootstrap → tunnels → resolvers → consoles → monitoring → cutover. Don't scaffold later stages ahead.
- Every live change (router, VPS, home Technitium) is proposed with the exact change and waits for Todd's go.
- No secrets in the repo; WireGuard keys and passwords come from 1Password (`op-sa` reads; Todd creates/edits items).
- The VPSs must never answer DNS on their public addresses. Two layers, each sufficient alone: Technitium bind + ACL, and ufw.
- Technitium runs with `network_mode: host` (Docker-published ports bypass ufw).
- Router changes through the mikrotik_* MCP tools; NetBox updated in the same task.
- Docs changes ride in docs PR #1222 or the build's single docs bucket PR.

## Review Focus

1. Technitium starting before `wg-home` is up at boot: it must still bind the tunnel IP (systemd ordering), never fall back to 0.0.0.0.
2. A Technitium settings reset or rebuild with default config: ufw alone must still keep 53/853 closed publicly.
3. Router forward drop rule placed above `accept established,related,untracked`: handshake works, DNS replies die (see public-edge.md).
4. Both tunnels down: uncached names must SERVFAIL rather than leak recursion from home.
5. A Technitium image bump: natter and blather must not restart in the same hour slot.

---

### Task 1: Provision the VPSs and public DNS names

**Files:**
- Create: `kubernetes/apps/network/external-dns/cloudflare/dns-upstream-dnsendpoint.yaml` (pattern: `hullabaloo-dnsendpoint.yaml`)
- Modify: `kubernetes/apps/network/external-dns/cloudflare/kustomization.yaml`

- [x] **Step 1:** Todd orders both 2 GB VPSs (Ubuntu 26.04) in different data centers and passes on the public IPs.
  - 2026-12-07: natter 192.210.150.84 (RackNerd New York), blather 64.188.8.13 (RackNerd Chicago).
- [x] **Step 2:** DNSEndpoint with A records `natter.greyrock.io` and `blather.greyrock.io` (DNS-only, no other names). PR, merge on Todd's go.
- [x] **Step 3:** Verify from skedaddle: `getent hosts natter.greyrock.io blather.greyrock.io` returns the two IPs.
  - 2026-12-07: PR #1223 merged; both resolve from skedaddle.

### Task 2: WireGuard keys in 1Password

**Interfaces:**
- Produces: items `Infrastructure/Natter - Wireguard - MikroTik` and `Infrastructure/Blather - Wireguard - MikroTik`, fields `private_key`, `public_key` (the VPS's), `server_public_key` (the router interface's), mirroring `Skedaddle - Wireguard - MikroTik Public Edge`.

- [x] **Step 1:** Create `wg-natter` and `wg-blather` on office-gw (listen port unused but set, MTU 1420, disabled until Task 4) so RouterOS generates their keys; read back each public key.
- [x] **Step 2:** Give Todd the commands to generate each VPS keypair locally and create the two items (fish, `read -s` for secrets).
- [x] **Step 3:** Verify with `op-sa` that both items have all three fields (read field names only, never print values).
  - 2026-12-07: `wg-natter` (51831) and `wg-blather` (51832) created disabled; both items have the three 44-character fields.

### Task 3: Ansible bootstrap (natter, blather)

**Files:**
- Create: `ansible/dns-upstream/inventory.yaml` (both hosts; host vars `tunnel_address`, `router_tunnel_address`, `wg_item`), pattern `ansible/dns/inventory.yaml`
- Create: `ansible/dns-upstream/playbook.yaml`, ported from `ansible/hullabaloo/playbook.yaml` minus Caddy, Fluxer, backups, voice sysctl
- Create: `ansible/dns-upstream/templates/wg-home.conf.j2`, `crowdsec-firewall-bouncer.yaml.j2`, `docker-after-wg.conf` (systemd drop-in)
- Create: `docker/natter/.doco-cd/docker-compose.app.yaml`, `docker/blather/.doco-cd/docker-compose.app.yaml`

**Interfaces:**
- Produces: `wg-quick@wg-home` with `Address = <tunnel_address>/32`, `ListenPort = 51820`, `MTU = 1420`, one peer (router public key) `AllowedIPs = <router_tunnel_address>/32, 10.1.20.23/32, 10.1.20.25/32, 10.1.20.10/32`, no Endpoint. Docker starts after it (`After=`/`Requires=wg-quick@wg-home.service`).
- Produces: ufw default deny; allow 22/tcp, 51820/udp; on `wg-home` only: 53 udp+tcp from the three home sources, 5380/tcp from 10.1.20.23. Nothing else.
- Produces: doco-cd with `POLL_CONFIG` using `schedule` (natter `5 * * * *`, blather `35 * * * *`), no public webhook name.

- [x] **Step 1:** (superseded: hourly interval like the other hosts, so a restart deploys) Confirm the deployed doco-cd version supports poll `schedule` (doco-cd poll config docs); if not, stop and ask.
  - 2026-12-07: v0.139.0 `internal/config/poll/poll_config.go` has `schedule`; `interval` must be left unset.
- [x] **Step 2:** Write the files; CrowdSec items (`bouncer_key_<host>`, `<host>_machine_password`) requested from Todd first, same layout as hullabaloo.
  - 2026-12-07: CrowdSec fields added, LAPI registers both bouncers and allows both IPs (PR #1226), machines added with `cscli machines add`. Files in `ansible/dns-upstream/`, `docker/natter/`, `docker/blather/`.
- [x] **Step 3:** `ansible-playbook --check --diff` against each host, then the real run once Todd says go.
  - Result (2026-12-07): real runs done on both hosts (check mode stopped on fresh-image gaps, fixed in #1229/#1230); later runs `--tags firewall,wireguard,technitium` finished failed=0.
- [x] **Step 4:** Verify on each host: `sudo ufw status verbose` matches the list above; `systemctl show docker -p After` includes `wg-quick@wg-home.service`; `sudo docker ps` shows doco-cd healthy.
  - Result (2026-12-07): ufw active with the listed rules plus 443 from 10.1.10.0/24 on wg-home; Docker drop-in orders after wg-quick@wg-home; doco-cd running.

### Task 4: Router tunnels and firewall

**Interfaces:**
- Consumes: Task 2 keys, Task 1 names.
- Produces: handshaking tunnels; routes via the connected /30s.

- [x] **Step 1:** Propose, then apply: addresses 10.254.53.1/30 on `wg-natter`, 10.254.53.5/30 on `wg-blather`; peers with endpoint `<vps>.greyrock.io:51820`, persistent-keepalive 25s, allowed-address the VPS /32; interfaces in no interface list.
  - Result (2026-12-07): interfaces, addresses and peers live on office-gw; handshakes on both.
- [x] **Step 2:** Forward rule `upstream dns: drop new from wg-natter/wg-blather` (connection-state=new, in-interface each), placed below `accept established,related, untracked`.
  - Result (2026-12-07): drop rules sit right below `accept established,related, untracked`; only DNS (rules 10/11) and 10.1.20.23 tcp/443 (dexd) get through, above them.
- [x] **Step 3:** Verify: peer `last-handshake` recent on both; `mikrotik_check_route_path` from VLAN 20 to 10.254.53.2 goes via office-crs309 → office-gw → wg-natter; ping 10.254.53.2 and .6 from hobnob; from natter, `ping 10.1.20.23` gets no new-connection path into home beyond replies (forward drop counter increments on a test).
  - Result (2026-12-07): handshakes recent; hobnob reaches .2/.6; test packets from natter were counted by the drop rule.
- [x] **Step 4:** WAN-change check: disable/enable ether1 DHCP client (Todd's go, maintenance moment) or wait for a natural change; tunnels re-handshake without touching the VPSs.
  - Result (2026-12-07): accepted by design, not tested (WAN IP can't be changed easily). The router initiates to `<vps>.greyrock.io:51820` with keepalive 25s; the VPS configs have no Endpoint, so they follow the router's new address on its next packet, as wg-public-edge does.

### Task 5: Technitium on natter and blather

**Files:**
- Create: `docker/natter/.doco-cd.yaml`, `docker/blather/.doco-cd.yaml` (pattern: `docker/hobnob/.doco-cd.yaml`; secrets `TECHNITIUM_ADMIN_PASSWORD` from new items `Docker/Technitium - natter`, `Docker/Technitium - blather`)
- Create: `docker/natter/01-crowdsec/…`, `docker/blather/01-crowdsec/…` (hullabaloo's, without the Caddy acquisition)
- Create: `docker/natter/02-technitium/docker-compose.yaml`, `docker/blather/02-technitium/docker-compose.yaml` (pattern: hobnob's technitium service only; separate image references per host)
- Modify: `ansible/dns-upstream/playbook.yaml` (settings task)

**Interfaces:**
- Produces: first-start env `DNS_SERVER_DOMAIN=<host>.greyrock.io`, `DNS_SERVER_WEB_SERVICE_LOCAL_ADDRESSES=<tunnel IP>`, `DNS_SERVER_WEB_SERVICE_HTTP_PORT=5380`, plus whichever recursion/endpoint vars Technitium's DockerEnvironmentVariables.md offers.
- Produces: an Ansible `technitium` tag that POSTs `/api/settings/set` on `http://<tunnel IP>:5380` from the host: `dnsServerLocalEndPoints=<tunnel IP>:53`, `recursion=UseSpecifiedNetworkACL`, `recursionNetworkACL=10.1.20.23,10.1.20.25,10.1.20.10`, `dnssecValidation=true`, `qnameMinimization=true`, `eDnsClientSubnet=false`, `logQueries=false`, `enableDnsOverHttps=false`, `enableDnsOverTls=false`, `enableDnsOverQuic=false`, `forwarders=false`. Confirm each name against Technitium 15.x APIDOCS before use.

- [x] **Step 1:** Todd creates the two Technitium admin items; compose + settings task written; PR; merge on go.
  - Result (2026-12-07): merged (#1233).
- [x] **Step 2:** doco-cd deploys (restart doco-cd if Todd wants it now); run the `technitium` tag.
  - Result (2026-12-07): deployed; `technitium` tag applied on both.
- [x] **Step 3:** Verify on each host: `sudo ss -lnptu | grep -E ':53 |:853 |:5380 '` shows only the tunnel IP; from hobnob `dig @10.254.53.2 +dnssec cloudflare.com` returns `ad` flag; from a VLAN 10 client (not an allowed source, if reachable) the query is refused or times out.
  - Result (2026-12-07): 53 on the tunnel IP only, console on 127.0.0.1:5380; `ad` flag for cloudflare.com, SERVFAIL for dnssec-failed.org; public 53/853/5380 closed from skedaddle. VLAN 10: ordinary clients never reach the VPSs on 53 (capture dst-nats them to hobnob; conntrack showed reply-src 10.1.20.23); from Home Assistant (10.1.10.3, exempt from capture) udp and tcp to 10.254.53.2 and udp to 10.254.53.6 time out. VLAN 20 (no capture): codswallop (10.1.20.12) udp and tcp to both time out, while kerfuffle (10.1.20.10, allowed) gets answers.
- [x] **Step 4:** Reboot test (Todd's go): reboot natter; after boot, `ss` still shows the tunnel-IP-only bind.
  - Result (2026-12-07): natter rebooted; Technitium came back bound to 10.254.53.2 only, console loaded afterwards.

### Task 6: Consoles through Traefik on each VPS

Changed during the build (#1235, #1240, #1241): Traefik runs on natter and blather themselves (host network, tunnel IP:443, `*.internal.greyrock.io` via Cloudflare DNS-01) in front of Technitium on 127.0.0.1:5380 and Gatus on 127.0.0.1:8080. Internal (10.1.10.0/24) reaches them through the tunnel (AllowedIPs + ufw 443). Names come from dexd on each host (TXT_OWNER `dexd-<host>`), not hand-made records.

- [x] **Step 1:** Traefik + routes on each VPS; names `technitium-<host>` and `gatus-<host>.internal.greyrock.io` → tunnel IP.
  - Result (2026-12-07): dexd created all four names; hobnob's routes for the VPSs removed.
- [x] **Step 2:** Verify both consoles load with a valid certificate; nothing on the public IPs.
  - Result (2026-12-07): consoles and Gatus pages load from the Mac (Let's Encrypt wildcard); 443 and 5380 closed on both public IPs from skedaddle.

### Task 7: Monitoring

**Files:**
- Modify: `kubernetes/apps/observability/blackbox-exporter/app/helmrelease.yaml` (a `dns` module)
- Modify: `kubernetes/apps/observability/blackbox-exporter/app/probes.yaml`
- Create: a PrometheusRule next to blackbox-exporter (check first whether an existing rule already alerts on `probe_success`)
- Modify: `docker/skedaddle/04-gatus/config/config.yaml`

Today nothing checks the DNS service on hobnob or gabble: node-exporter `TargetDown` only covers the host, not Technitium. kerfuffle resolves through hobnob and gabble (`kubernetes/talos/cluster.yaml.j2` nameservers), so with both down Alertmanager may not reach Pushover. The backstop is skedaddle Gatus `home/heartbeat`: when the Watchdog push stops arriving, it alerts from outside. While cached, serve-stale (3-day default) probably keeps `api.pushover.net` and the heartbeat name resolving.

- [x] **Step 1:** Probes, set up and alerting before the cutover:
  - Result (2026-12-07): blackbox `dns_home` (dns-probe.internal.greyrock.io = 192.0.2.1), `dns_home_public` (cloudflare.com), `dns_upstream`, `wg_upstream` live (#1236, #1239); every series present and 1.
  - home Technitium, each of `10.1.20.23:53` and `10.1.20.25:53`: a local name (`hobnob.internal.greyrock.io`) and, after Task 8, a non-local name (the upstream path);
  - ICMP to 10.254.53.2 and .6 (tunnel up);
  - DNS to `10.254.53.2:53` and `10.254.53.6:53` (VPS resolvers).
- [x] **Step 2:** Rules:
  - Result (2026-12-07): HomeDnsDown, HomeDnsDegraded, UpstreamDnsDegraded, UpstreamDnsDown loaded, inactive.
  - hobnob DNS failing for 2m → critical (capture sends every client to hobnob alone);
  - gabble DNS failing → warning;
  - one VPS probe failing for 5m → warning;
  - both VPS probes failing → critical.
- [x] **Step 2a:** ~~alerting.md note about home/heartbeat~~ replaced: Gatus on natter and blather (#1240) checks hobnob and gabble over the tunnels and alerts through Pushover; the VPSs resolve through their provider, so this still alerts when all home DNS is down.
  - Result (2026-12-07): all 4 checks pass on each VPS; cluster Gatus also pings natter and blather (#1237).
- [x] **Step 3:** skedaddle Gatus: per VPS public IP, an endpoint that alerts when 53/udp, 53/tcp or 853/tcp answers (confirm how Gatus expresses an expected failure; `[CONNECTED] == false` on tcp, DNS endpoint expectation for udp), with `alerts: [{type: pushover}]`.
  - Result (2026-12-07): six checks (UDP 53 not NOERROR, TCP 53 and 853 not connecting, per VPS) all passing.
- [x] **Step 4:** Verify `count(probe_success{...})` has series for every target and Gatus shows the endpoints green; disable `wg-natter` briefly (Todd's go) and see the warning fire and resolve.
  - Result (2026-12-07): wg-natter disabled 12:48–13:05. UpstreamDnsDegraded fired for natter DNS and tunnel and resolved after re-enable. First run showed natter's Gatus sending four home-DNS alerts for a tunnel loss; fixed in #1243 (tunnel-first suites, factual alert text with a `host` label). Retest: one Pushover "natter tunnel to home is down" at 13:00, resolved at 13:06; Todd confirmed alerts and clears in Pushover.

### Task 8: Cutover home Technitium

- [x] **Step 1:** Propose the exact change, then on hobnob (cluster primary) `/api/settings/set`: `forwarders=10.254.53.2,10.254.53.6`, `forwarderProtocol=Udp`, `concurrentForwarding=true`, `forwarderConcurrency=2`, `serveStale=true`. Rollback: `forwarders=false`.
  - Result (2026-12-07): only `forwarders` changed (none → 10.254.53.2,10.254.53.6) at 13:08:28; protocol Udp, concurrent forwarding x2, serve stale (3 days), DNSSEC, QNAME minimization, ECS off were already set.
- [x] **Step 2:** Verify gabble shows the same settings (cluster sync); natter and blather dashboards both show queries.
  - Result (2026-12-07): gabble had the forwarders 12 s later; both resolve public, random uncached and internal names, SERVFAIL for dnssec-failed.org; natter and blather logged ~111 queries each from hobnob and 22–23 from gabble, all NOERROR.
- [x] **Step 3:** Both tunnels down (Todd's go): random uncached name → SERVFAIL from hobnob and gabble; a cached name still answers (stale).
  - Result (2026-12-07): both disabled ~13:10 for under a minute. New name → SERVFAIL in 2 s on hobnob and gabble; cached github.com still answered on both; new names resolved again right after re-enable. Second run 13:30–13:34: UpstreamDnsDown fired (critical, "Neither natter nor blather is answering DNS over its tunnel"), all cleared by 13:35:32 after re-enable. HomeDnsDown for hobnob also fired, wrongly: hobnob answered throughout, only its public-name probe failed (open item).
- [x] **Step 4:** Router `torch`/sniff on ether1 for port 53/853 from 10.1.20.23 and .25: nothing except Traefik's ACME checks.
  - Result (2026-12-07): torch is not permitted for the MCP user; connection tracking instead: 168 connections from 10.1.20.23/.25 to 10.254.53.x:53, none to any other address on 53 or 853.
- [x] **Step 5:** From outside (skedaddle): `dig @<natter IP>`, `dig +tcp @<natter IP>`, `nc -zv -w3 <natter IP> 853`, same for blather: no answer.
  - Result (2026-12-07): covered by skedaddle Gatus (six checks: UDP 53 not NOERROR, TCP 53 and 853 closed, per VPS), all passing.

### Task 9: NetBox and docs

- [x] **Step 1:** NetBox: prefix 10.254.53.0/24 ("WireGuard to natter/blather (upstream DNS)") and the four tunnel IPs, recorded the way 10.254.45.0/24 is.
  - Result (2026-12-07): prefix 10.254.53.0/24 (role VPN, site Home) added; router-side 10.254.53.1 and .5 were already synced by netbox-inbound, descriptions added. VPS ends not recorded, as with 10.254.45.0/24.
- [x] **Step 2:** New `docs/network/upstream-dns.md` (layout, settings, verify commands, rollback); `docker/natter/README.md` and `docker/blather/README.md` if hullabaloo's README pattern applies.
  - Result (2026-12-07): written; `docker/natter/README.md` and `docker/blather/README.md` point to it.
- [x] **Step 3:** Update `router-baseline.md` (new interfaces, forward rule), `docs/monitoring/alerting.md` (probes, Gatus checks), and docs PR #1222.
  - Result (2026-12-07): router-baseline (interfaces, firewall, DNS), alerting.md (sender, probes, rules, open-resolver checks, natter/blather Gatus), hobnob README (dexd, Traefik labels, forwarding); #1222 gets the index, overview, runbooks and operations entries.

### Task 10 (later): Back up hobnob and gabble Technitium

natter and blather rebuild from the repo (compose + Ansible `technitium` tag). hobnob and gabble hold state that lives only in Technitium (settings, blocking setup, cluster, users and zone permissions, reverse zones, hand-made PTRs); gabble is a cluster copy, not a backup.

- [x] **Step 1:** Inventory what exists only in hobnob's Technitium, checked against the live server.
  - Result (2026-12-07): zones, apps and their config, users/tokens/permissions, settings, cluster config. The cluster copies all but cluster, web service and log settings to dns-02 (`ClusterManager.TransferConfigAsync`), so dns-01 alone is backed up.
- [x] **Step 2:** Propose a backup (e.g. scheduled Technitium backup copied off the box) and a restore test.
  - Result (2026-12-07): `docker/dns-01/07-backup` (#1258, #1259): nightly, age-encrypted, R2 `home-ops-technitium-backups`, `TechnitiumBackupMissing` alert; 35 MB without query logs and block list caches. Restore test: the first backup restored into an isolated throwaway Technitium matched dns-01 on zones, every zone's records, users, permissions, blocking config and settings.

### Task 11 (later): Grafana dashboard for DNS

One dashboard for the whole DNS path: home Technitium (hobnob, gabble), natter and blather resolvers, the tunnels, the blackbox `dns_home` / `dns_home_public` / `dns_upstream` / `wg_upstream` probes and the related alerts.

- [ ] **Step 1:** Decide sources (blackbox probes in Prometheus; Technitium stats if exported) and panels with Todd.
- [ ] **Step 2:** Build it as a GrafanaDashboard next to the blackbox one, verify every panel has data.


### Task 12 (later): Rename hosts

Details from Todd to come.

- [ ] **Step 1:** Todd explains which hosts and the new names.
