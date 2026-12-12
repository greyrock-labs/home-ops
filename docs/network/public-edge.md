# Public edge

Public traffic for `*.greyrock.io` and `*.cadshosting.com` enters at `public-edge`, the RackNerd VPS, and reaches
`envoy-external` (10.1.25.41) over a dedicated WireGuard tunnel to `office-gw`; the public
names of the NixOS host `forge` (`git.greyrock.io`, `docs.greyrock.io`) go to its Caddy at
`10.1.20.32:443` the same way. Nothing at home is exposed to the internet except the tunnel's UDP
port.

```
client ─► public-edge caddy-l4 :443 / :80
            │  PROXY v2, raw TCP
            ▼
          public-edge (10.254.45.2) ══ WireGuard ══► office-gw wg-public-edge :51822
                                                      │  forward, no NAT
                                                      ▼
                                   envoy-external 10.1.25.41 :8443 / :8080
                                   forge 10.1.20.32 :443 (git, docs)
```

`ingress-ext.greyrock.io` and the `public-edge-*` names point at the VPS through the
`public-edge` DNSEndpoint in `kubernetes/apps/network/external-dns/cloudflare/`.
For cadshosting.com, see [cadshosting.com](#cadshostingcom).

## public-edge

`ansible/public-edge/playbook.yaml`, tag `public-edge`:

- `/etc/wireguard/public-edge.conf`: address `10.254.45.2/32`, MTU 1420, `Table = off`,
  one peer (`office-gw`) with `AllowedIPs = 10.1.25.41/32, 10.1.20.32/32, 10.1.20.10/32`. The endpoint is
  `home-wan.greyrock.io:51822`, a CNAME (the `public-edge` DNSEndpoint) to the router's
  MikroTik cloud DDNS name, `hmm0bddpjam.sn.mynetname.net`, which follows the DHCP WAN address.
- `public-edge-route.service` adds the only routes through the tunnel,
  `10.1.25.41/32`, `10.1.20.32/32` and kerfuffle's `10.1.20.10/32` (Prometheus scraping
  node-exporter on `10.254.45.2:9100`) `dev public-edge src 10.254.45.2`. With `Table = off`,
  wg-quick installs no routes itself, so the VPS reaches nothing else at home.
- The tunnel is in firewalld's `trusted` zone; office-gw's rules decide what enters it.

Keys come from 1Password, `Infrastructure/public-edge - Wireguard - MikroTik`:
`private_key` and `public_key` are public-edge's, and `server_public_key` is the router's.
The router's `public-edge` peer must carry the same `public_key`; public-edge's pair was rotated
on 2026-11-20.

Caddy (`docker/public-edge/03-caddy-l4/`) answers the names in `VPS_LOCAL_HOSTS` itself.
TLS for `git.greyrock.io` and `docs.greyrock.io` (by SNI) goes to `forge`'s Caddy at
`10.1.20.32:443`; their public names are CNAMEs to `ingress-ext.greyrock.io` written by
nix-config's DNS registration job, and a name is listed here when nix-config marks it
`public = true`. It forwards every other TLS connection on 443 to `10.1.25.41:8443`, every other
HTTP request on 80 to `:8080`. Anything on 443 that is not TLS is closed at the VPS and never
crosses the tunnel. Every hop carries PROXY v2, so Envoy and `forge`'s Caddy see the real client
address. Host SSH is on 22222. Git SSH is not public: only HTTPS reaches `forge`.

Requests public-edge makes to the public names arrive at Envoy as `104.168.59.58` from the
host and as `172.18.0.1` (the Docker bridge gateway) from containers.

doco-cd polls the GitHub mirror hourly. Restarting the `doco-cd` container applies a push
immediately.

## office-gw

The RB5009 (`office-gw`, 10.1.99.1).

- `wg-public-edge`: listen port 51822, MTU 1420, address `10.254.45.1/24`, a single peer
  `public-edge` with `allowed-address=10.254.45.2/32`.
- Input: `wireguard public edge` accepts UDP 51822 from `WAN`, only from 104.168.59.58, above
  `drop all not coming from LAN`. The interface is in no interface list, so everything
  else from it to the router hits that drop.
- Forward: `public edge: public-edge to envoy-external` accepts new TCP to `10.1.25.41`
  ports 8080 and 8443, `public edge: public-edge to forge` new TCP to `10.1.20.32` port 443.
  `public edge: drop everything else` drops the rest from the tunnel.
- No srcnat. Envoy's policy matches on `10.254.45.2`, so the source must arrive unchanged.

**The drop rule must sit below `accept established,related, untracked`.** The accept
rule only matches `connection-state=new`, and v4 forward is otherwise default-accept (see
[router-baseline.md](router-baseline.md)). If the drop sits above the established accept,
the handshake completes and every packet after it is dropped, and connections to the
edge hang with no response.

`10.1.25.41` is a BGP-advertised /32 the router learns from Cilium; traffic to it leaves on
VLAN 20 with no NAT.

## Cluster

`kubernetes/apps/network/envoy-gateway/gateway/` has `external/`, `internal/` and `shared/`.

`envoy-external` has two sets of listeners:

| Listener                                   | Port               | PROXY protocol | Used by                          |
| ------------------------------------------ | ------------------ | -------------- | -------------------------------- |
| `http` / `https`             | 80 / 443    | not accepted   | direct connections to 10.1.25.41 |
| `http-proxy` / `https-proxy` | 8080 / 8443 | required       | public-edge                      |

Each proxy listener has its own ClientTrafficPolicy with `proxyProtocol.optional: false`.
The http-proxy and https-proxy policies strip any incoming `x-forwarded-for`, so the client
address comes only from the PROXY header. `https-redirect` covers `http-proxy` too and
redirects to port 443.

`envoy-external-ingress` (CiliumNetworkPolicy) allows the direct listener, health and
metrics ports from anywhere, and the two proxy ports only from `10.254.45.2/32`. That is
what keeps other hosts from sending forged PROXY headers.

`envoy-external-crowdsec` (SecurityPolicy) sends every HTTP request on `envoy-external`
to the CrowdSec bouncer over ext_authz; see [CrowdSec](#crowdsec). `envoy-internal` has no
such policy.

## cadshosting.com

cadshosting.com is a second public domain on the same edge, kept unlinked from greyrock.io.
It has its own certificate, and no DNS record points at a greyrock.io name. The VPS address
is the only thing the two share.

- `cadshosting-com` (`shared/certificate-cadshosting-com.yaml`) covers `cadshosting.com`
  and `*.cadshosting.com` in the secret `cadshosting-com-tls`, from the same
  `gts` DNS-01 issuer. The Cloudflare tokens in 1Password
  `Cloudflare - Cert Manager` and `Cloudflare - External DNS` have DNS edit on the
  cadshosting.com zone.
- `envoy-external-cadshosting` (`external/listenerset-cadshosting.yaml`) is a ListenerSet
  on `envoy-external`, which allows ListenerSets from its own namespace. It has `https`
  (443) and `https-proxy` (8443) for `*.cadshosting.com`, both on `cadshosting-com-tls`, and
  the annotation `external-dns.kubernetes.io/target: ingress-ext.cadshosting.com`.
- `envoy-external-cadshosting-https-proxy` repeats `envoy-external-https-proxy` for the
  ListenerSet's `https-proxy`. A policy that names a Gateway listener in `sectionName` does
  not reach ListenerSet listeners. Gateway-wide policies do: Envoy's config for these routes
  has the `envoy-external-crowdsec` ext_authz, the Lua filter and the shared
  BackendTrafficPolicy's compression. Keep the two https-proxy policies identical, because
  both listeners share Envoy's 8443 listener.
- external-dns (`cloudflare`) has `cadshosting.com` in `domainFilters` and runs with
  `enableGatewayListenerSets: true`. A ListenerSet's target annotation overrides its
  Gateway's, so routes on the ListenerSet get `CNAME ingress-ext.cadshosting.com`.
- `ingress-ext.cadshosting.com` is an A record for the VPS in the `public-edge`
  DNSEndpoint, next to `ingress-ext.greyrock.io`.

A new hostname needs no VPS change. Caddy forwards every TLS name it does not serve itself.

### Adding a cadshosting.com site

Attach the route to the ListenerSet, not to the Gateway:

```yaml
route:
  app:
    hostnames:
      - <app>.cadshosting.com
    parentRefs:
      - group: gateway.networking.k8s.io
        kind: ListenerSet
        name: envoy-external-cadshosting
        namespace: network
```

A cadshosting.com hostname attached to `envoy-external` directly gets a CNAME to
`ingress-ext.greyrock.io`. Only `<name>.cadshosting.com` matches the listeners and the
certificate; the apex and deeper names do not.

At home, local DNS answers queries even when they are sent to `1.1.1.1`. Check the public
record over DNS-over-HTTPS, and the site through the VPS:

```
curl -s -H 'accept: application/dns-json' 'https://cloudflare-dns.com/dns-query?name=<app>.cadshosting.com&type=A'; curl -sS -o /dev/null -w '%{http_code}\n' --resolve <app>.cadshosting.com:443:104.168.59.58 https://<app>.cadshosting.com/
```

The answer should be `<app>.cadshosting.com` → `ingress-ext.cadshosting.com` →
`104.168.59.58`, and the site should return the app's response with the cadshosting.com
certificate.

## CrowdSec

CrowdSec bans and filters at the point where TLS ends and the real client address is known:
`envoy-external`, and Caddy on the NixOS host `forge`. One LAPI in the cluster holds every
decision, and Envoy, `forge`'s Caddy and the public-edge, fluxer, resolver-01 and resolver-02
firewalls enforce them.

```
envoy-external access log ─────► agent (DaemonSet) ──┐
public-edge sshd (journald) ───► public-edge agent ──┤
fluxer sshd + Caddy logs ──► fluxer agent ───────────┤
forge Caddy logs ──► forge agent (NixOS) ───────────┤
resolver-01, -02 sshd (journald) ► their agents ─────┼─► LAPI (crowdsec/crowdsec) ◄── CAPI + Console blocklists
AppSec (WAF) alerts ─────────────────────────────────┘        │
                                                              ├─► envoy bouncer ─► ext_authz on envoy-external
                                                              ├─► public-edge firewall bouncer ─► iptables/ipset
                                                              ├─► fluxer firewall bouncer ─► iptables/ipset
                                                              ├─► forge Caddy bouncer (+ AppSec) ─► public sites
                                                              └─► resolver-01, -02 firewall bouncers ─► iptables/ipset
```

### Cluster (`kubernetes/apps/crowdsec/crowdsec/`)

- `app/`: the CrowdSec chart. LAPI keeps its sqlite database on a `miroir-local` PVC with WAL
  on. The agent reads only the `envoy` container's logs from `envoy-external` pods, parsed by
  `yanis-kouidri/envoy` (it understands Envoy Gateway's default JSON access log). Scenarios:
  `crowdsecurity/base-http-scenarios` and `crowdsecurity/http-cve`. AppSec listens on 7422
  with `appsec-virtual-patching` and `appsec-generic-rules`.
- `bouncer/`: `kdwils/envoy-proxy-crowdsec-bouncer`. It streams decisions from LAPI and
  forwards each request's method, URL and headers (not the body) to AppSec. A banned IP or an
  AppSec block gets 403.
- `envoy-external-crowdsec` (in the envoy-gateway `external/` tree) is the SecurityPolicy that
  points ext_authz at the bouncer.
- Both layers fail open. If the bouncer is down, Envoy passes requests unchecked. If AppSec
  errors, the bouncer still enforces LAPI bans but lets the request through.
- The home WAN is never banned: the `greyrock/home-wan` postoverflow resolves
  `home-wan.greyrock.io` on each alert, so it follows the DHCP address.
  Private ranges are whitelisted by `crowdsecurity/whitelists`.

LAPI is enrolled in the CrowdSec Console as `home-ops` (free plan; decision management in the
Console needs a paid plan). Besides the community blocklist, it pulls the blocklists
subscribed in the Console.

### public-edge

- The CrowdSec container (`docker/public-edge/01-crowdsec/`) is agent-only. It parses host
  sshd from the host journal (it needs the host's `/etc/machine-id` to find it), applies `custom/gafam-asn` and the same `greyrock/home-wan` whitelist
  as the cluster, and sends alerts to the cluster LAPI as machine `public-edge`. Decisions from `gafam-asn` are
  enforced at Envoy too.
- The firewall bouncer (`docker/public-edge/02-crowdsec-bouncer/`, a container with host
  networking) pulls decisions from the same LAPI every 10s and drops banned addresses in iptables.
  `retry_initial_connect` keeps it retrying, with its rules in place, if LAPI is unreachable
  when it starts. While running, it keeps its current rules through LAPI outages.
- Both reach LAPI at `crowdsec-lapi.greyrock.io`, an HTTPRoute on `envoy-external`. Its own
  SecurityPolicy, `crowdsec-lapi`, allows only `104.168.59.58`, `172.18.0.1`, fluxer's
  `192.3.55.67`, the resolvers' public addresses and `forge`'s `10.1.20.31`, and replaces the
  Gateway's ext_authz for that route, so a ban on any of them cannot cut it off from LAPI.

### forge

- The NixOS host `forge` (greyrock-labs/nix-config, `docs/ingress.md#crowdsec`) serves
  `git.greyrock.io` and `docs.greyrock.io` publicly. Its agent-only CrowdSec reads Caddy's access
  logs and reports as machine `forge`; Caddy's CrowdSec plugin is the bouncer `forge` and asks
  AppSec about each request.
- It reaches LAPI and AppSec from the LAN as `10.1.20.31`. AppSec is otherwise only reachable
  inside the cluster, so `crowdsec-appsec.greyrock.io` is an HTTPRoute on `envoy-external` to
  `crowdsec-appsec-service:7422`, with its own SecurityPolicy, `crowdsec-appsec`, allowing only
  `forge`.
- Its keys are copies, in 1Password's `NixOS/CrowdSec - forge`, of the fields below.

### fluxer

- The Fluxer VPS (`docker/fluxer/`, `ansible/fluxer/`). Its agent-only CrowdSec
  container (`01-crowdsec`) parses host sshd from journald and Caddy's access logs from
  `/var/log/caddy`, applies the `greyrock/home-wan` whitelist, and sends alerts to the
  cluster LAPI as machine `fluxer`.
- Its host firewall bouncer works like public-edge's (Ansible tag `crowdsec`), including the
  `DOCKER-USER` chain that covers Caddy's and Fluxer's published ports.
- It reaches `crowdsec-lapi.greyrock.io` through public-edge like any other client, and arrives
  as `192.3.55.67` for both the agent and the bouncer. If public-edge or home is down, the
  bouncer keeps its current rules but gets no new decisions.

### Credentials

All in the 1Password item `Infrastructure - Automation/CrowdSec`:

| Field                         | Used by                                                             |
| ----------------------------- | ------------------------------------------------------------------- |
| `password`                    | Console enrollment key (`ENROLL_KEY` on LAPI)                       |
| `bouncer_key_envoy`           | envoy bouncer; registered on LAPI by `BOUNCER_KEY_envoy`            |
| `bouncer_key_public_edge`       | public-edge firewall bouncer; registered by `BOUNCER_KEY_public_edge`   |
| `public_edge_machine_password`  | public-edge agent (`AGENT_PASSWORD` via doco-cd)                      |
| `bouncer_key_fluxer`      | fluxer firewall bouncer; registered by `BOUNCER_KEY_fluxer` |
| `fluxer_machine_password` | fluxer agent (`AGENT_PASSWORD` via doco-cd)                     |
| `bouncer_key_forge` | forge's Caddy bouncer; registered by `BOUNCER_KEY_forge` |
| `forge_machine_password` | forge agent (NixOS; copy in `NixOS/CrowdSec - forge`) |
| `bouncer_key_resolver_01`          | resolver-01 firewall bouncer; registered by `BOUNCER_KEY_resolver_01`         |
| `resolver_01_machine_password`     | resolver-01 agent (NixOS; copies of both in `NixOS/CrowdSec - resolver-01`) |
| `bouncer_key_resolver_02`         | resolver-02 firewall bouncer; registered by `BOUNCER_KEY_resolver_02`       |
| `resolver_02_machine_password`    | resolver-02 agent (NixOS; copies of both in `NixOS/CrowdSec - resolver-02`) |

Bouncer keys are re-registered from the env vars on every LAPI start. The `public-edge`,
`fluxer`, `forge`, `resolver-01` and `resolver-02` machines are not: they live in the LAPI database. To add one for the first time,
or again if that PVC is lost:

```
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add public-edge --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.PUBLIC_EDGE_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add fluxer --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.FLUXER_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add forge --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.FORGE_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add resolver-01 --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.RESOLVER_01_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add resolver-02 --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.RESOLVER_02_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
```

### Adding a host

A new VPS reports to LAPI as a machine (its agent) and pulls decisions as a bouncer (its
firewall bouncer). #1226, which added resolver-01 and resolver-02 under their old names natter
and blather, is a complete example. `<host>` is the host's inventory name (`resolver-01`); in
1Password fields and secret keys its hyphens become underscores (`<host_>`, `resolver_01`).

1. In the 1Password item `Infrastructure - Automation/CrowdSec`, add `bouncer_key_<host_>` and
   `<host_>_machine_password` (random strings). The host side and the cluster side both read
   them from here.
2. `kubernetes/apps/crowdsec/crowdsec/app/externalsecret.yaml`: map them into
   `crowdsec-secret` as `BOUNCER_KEY_<host_>` and `<HOST_>_MACHINE_PASSWORD`.
3. `kubernetes/apps/crowdsec/crowdsec/app/helmrelease.yaml`: add `BOUNCER_KEY_<host_>` to
   the LAPI environment from `crowdsec-secret`. LAPI registers every `BOUNCER_KEY_*` at
   start, and the new variable rolls the pod.
4. `kubernetes/apps/crowdsec/crowdsec/app/securitypolicy.yaml`: add the host's public
   address (`/32`) to `clientCIDRs` of the `crowdsec-lapi` policy. Any other address gets
   403 from `crowdsec-lapi.greyrock.io`.
5. On the host: an agent-only `01-crowdsec` stack in `docker/<host>/`, copied from a
   neighbour, with `AGENT_USERNAME: <host>` and `CROWDSEC_AGENT_PASSWORD` from
   `<host_>_machine_password` in the host's `.doco-cd.yaml` `external_secrets`. The firewall
   bouncer is the host playbook's `crowdsec` tag; it reads `bouncer_key_<host_>` (see
   `ansible/fluxer/playbook.yaml`).
6. After the cluster change is deployed, add the machine with the `cscli machines add`
   command above, using the host's name and password field. Machines are not registered from
   the environment.
7. Add the host to the tables and the diagram in this section, then check it with the
   commands below: the bouncer and the machine both show a recent pull or heartbeat.

### Checking CrowdSec

```
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli bouncers list; kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines list; kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli alerts list
```

Every bouncer and machine should show a recent pull or heartbeat. Parsing:

```
kubectl -n crowdsec exec ds/crowdsec-agent -c crowdsec-agent -- cscli metrics show acquisition parsers whitelists
```

Every Envoy line should be parsed; whitelisted lines should come only from private addresses.

To see whether an address is banned and why:

```
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli decisions list --ip <address>
```

A 403 from Envoy shows `response_code_details: ext_authz_denied` in the `envoy-external`
access log. On public-edge, `sudo ipset list -n | grep crowdsec` lists the ban sets.

## Checking it

From public-edge:

```
sudo wg show public-edge; ip route get 10.1.25.41
```

The latest handshake should be under two minutes old, and the route should leave via
`public-edge` with `src 10.254.45.2`.

From outside, forcing the VPS address:

```
curl -sS -o /dev/null -w '%{http_code}\n' --resolve status.greyrock.io:443:104.168.59.58 https://status.greyrock.io/
```

If connections open and then hang, watch Hubble on the node running `envoy-external`:

```
kubectl -n kube-system exec <cilium pod on that node> -c cilium-agent -- hubble observe --ip 10.254.45.2 --last 25 -o compact
```

A repeating SYN-ACK with no ACK from `10.254.45.2` means `office-gw` is dropping the
tunnel's return path. Check the forward rule order.
