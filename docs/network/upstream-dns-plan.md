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
- [ ] **Step 3:** `ansible-playbook --check --diff` against each host, then the real run once Todd says go.
- [ ] **Step 4:** Verify on each host: `sudo ufw status verbose` matches the list above; `systemctl show docker -p After` includes `wg-quick@wg-home.service`; `sudo docker ps` shows doco-cd healthy.

### Task 4: Router tunnels and firewall

**Interfaces:**
- Consumes: Task 2 keys, Task 1 names.
- Produces: handshaking tunnels; routes via the connected /30s.

- [ ] **Step 1:** Propose, then apply: addresses 10.254.53.1/30 on `wg-natter`, 10.254.53.5/30 on `wg-blather`; peers with endpoint `<vps>.greyrock.io:51820`, persistent-keepalive 25s, allowed-address the VPS /32; interfaces in no interface list.
- [ ] **Step 2:** Forward rule `upstream dns: drop new from wg-natter/wg-blather` (connection-state=new, in-interface each), placed below `accept established,related, untracked`.
- [ ] **Step 3:** Verify: peer `last-handshake` recent on both; `mikrotik_check_route_path` from VLAN 20 to 10.254.53.2 goes via office-crs309 → office-gw → wg-natter; ping 10.254.53.2 and .6 from hobnob; from natter, `ping 10.1.20.23` gets no new-connection path into home beyond replies (forward drop counter increments on a test).
- [ ] **Step 4:** WAN-change check: disable/enable ether1 DHCP client (Todd's go, maintenance moment) or wait for a natural change; tunnels re-handshake without touching the VPSs.

### Task 5: Technitium on natter and blather

**Files:**
- Create: `docker/natter/.doco-cd.yaml`, `docker/blather/.doco-cd.yaml` (pattern: `docker/hobnob/.doco-cd.yaml`; secrets `TECHNITIUM_ADMIN_PASSWORD` from new items `Docker/Technitium - natter`, `Docker/Technitium - blather`)
- Create: `docker/natter/01-crowdsec/…`, `docker/blather/01-crowdsec/…` (hullabaloo's, without the Caddy acquisition)
- Create: `docker/natter/02-technitium/docker-compose.yaml`, `docker/blather/02-technitium/docker-compose.yaml` (pattern: hobnob's technitium service only; separate image references per host)
- Modify: `ansible/dns-upstream/playbook.yaml` (settings task)

**Interfaces:**
- Produces: first-start env `DNS_SERVER_DOMAIN=<host>.greyrock.io`, `DNS_SERVER_WEB_SERVICE_LOCAL_ADDRESSES=<tunnel IP>`, `DNS_SERVER_WEB_SERVICE_HTTP_PORT=5380`, plus whichever recursion/endpoint vars Technitium's DockerEnvironmentVariables.md offers.
- Produces: an Ansible `technitium` tag that POSTs `/api/settings/set` on `http://<tunnel IP>:5380` from the host: `dnsServerLocalEndPoints=<tunnel IP>:53`, `recursion=UseSpecifiedNetworkACL`, `recursionNetworkACL=10.1.20.23,10.1.20.25,10.1.20.10`, `dnssecValidation=true`, `qnameMinimization=true`, `eDnsClientSubnet=false`, `logQueries=false`, `enableDnsOverHttps=false`, `enableDnsOverTls=false`, `enableDnsOverQuic=false`, `forwarders=false`. Confirm each name against Technitium 15.x APIDOCS before use.

- [ ] **Step 1:** Todd creates the two Technitium admin items; compose + settings task written; PR; merge on go.
- [ ] **Step 2:** doco-cd deploys (restart doco-cd if Todd wants it now); run the `technitium` tag.
- [ ] **Step 3:** Verify on each host: `sudo ss -lnptu | grep -E ':53 |:853 |:5380 '` shows only the tunnel IP; from hobnob `dig @10.254.53.2 +dnssec cloudflare.com` returns `ad` flag; from a VLAN 10 client (not an allowed source, if reachable) the query is refused or times out.
- [ ] **Step 4:** Reboot test (Todd's go): reboot natter; after boot, `ss` still shows the tunnel-IP-only bind.

### Task 6: Consoles through hobnob Traefik

**Files:**
- Modify: `docker/hobnob/01-traefik/docker-compose.yaml` (two configs + mounts like `technitium`)

- [ ] **Step 1:** Routers `technitium-natter` / `technitium-blather` → `http://10.254.53.2:5380` / `http://10.254.53.6:5380`; DNS names added the same way `technitium-hobnob.internal.greyrock.io` exists (check NetBox `dns_names` first).
- [ ] **Step 2:** Verify both consoles load with a valid certificate; `curl -m5 http://<VPS public IP>:5380` from skedaddle times out.

### Task 7: Monitoring

**Files:**
- Modify: `kubernetes/apps/observability/blackbox-exporter/app/helmrelease.yaml` (a `dns` module)
- Modify: `kubernetes/apps/observability/blackbox-exporter/app/probes.yaml`
- Create: a PrometheusRule next to blackbox-exporter (check first whether an existing rule already alerts on `probe_success`)
- Modify: `docker/skedaddle/04-gatus/config/config.yaml`

Today nothing checks the DNS service on hobnob or gabble: node-exporter `TargetDown` only covers the host, not Technitium. kerfuffle resolves through hobnob and gabble (`kubernetes/talos/cluster.yaml.j2` nameservers), so with both down Alertmanager may not reach Pushover. The backstop is skedaddle Gatus `home/heartbeat`: when the Watchdog push stops arriving, it alerts from outside. While cached, serve-stale (3-day default) probably keeps `api.pushover.net` and the heartbeat name resolving.

- [ ] **Step 1:** Probes, set up and alerting before the cutover:
  - home Technitium, each of `10.1.20.23:53` and `10.1.20.25:53`: a local name (`hobnob.internal.greyrock.io`) and, after Task 8, a non-local name (the upstream path);
  - ICMP to 10.254.53.2 and .6 (tunnel up);
  - DNS to `10.254.53.2:53` and `10.254.53.6:53` (VPS resolvers).
- [ ] **Step 2:** Rules:
  - hobnob DNS failing for 2m → critical (capture sends every client to hobnob alone);
  - gabble DNS failing → warning;
  - one VPS probe failing for 5m → warning;
  - both VPS probes failing → critical.
- [ ] **Step 2a:** Add to `docs/monitoring/alerting.md`: when every home resolver is down, the alert that arrives is skedaddle's `home/heartbeat`.
- [ ] **Step 3:** skedaddle Gatus: per VPS public IP, an endpoint that alerts when 53/udp, 53/tcp or 853/tcp answers (confirm how Gatus expresses an expected failure; `[CONNECTED] == false` on tcp, DNS endpoint expectation for udp), with `alerts: [{type: pushover}]`.
- [ ] **Step 4:** Verify `count(probe_success{...})` has series for every target and Gatus shows the endpoints green; disable `wg-natter` briefly (Todd's go) and see the warning fire and resolve.

### Task 8: Cutover home Technitium

- [ ] **Step 1:** Propose the exact change, then on hobnob (cluster primary) `/api/settings/set`: `forwarders=10.254.53.2,10.254.53.6`, `forwarderProtocol=Udp`, `concurrentForwarding=true`, `forwarderConcurrency=2`, `serveStale=true`. Rollback: `forwarders=false`.
- [ ] **Step 2:** Verify gabble shows the same settings (cluster sync); natter and blather dashboards both show queries.
- [ ] **Step 3:** Both tunnels down (Todd's go): random uncached name → SERVFAIL from hobnob and gabble; a cached name still answers (stale).
- [ ] **Step 4:** Router `torch`/sniff on ether1 for port 53/853 from 10.1.20.23 and .25: nothing except Traefik's ACME checks.
- [ ] **Step 5:** From outside (skedaddle): `dig @<natter IP>`, `dig +tcp @<natter IP>`, `nc -zv -w3 <natter IP> 853`, same for blather: no answer.

### Task 9: NetBox and docs

- [ ] **Step 1:** NetBox: prefix 10.254.53.0/24 ("WireGuard to natter/blather (upstream DNS)") and the four tunnel IPs, recorded the way 10.254.45.0/24 is.
- [ ] **Step 2:** New `docs/network/upstream-dns.md` (layout, settings, verify commands, rollback); `docker/natter/README.md` and `docker/blather/README.md` if hullabaloo's README pattern applies.
- [ ] **Step 3:** Update `router-baseline.md` (new interfaces, forward rule), `docs/monitoring/alerting.md` (probes, Gatus checks), and docs PR #1222.
