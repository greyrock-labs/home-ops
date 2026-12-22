# Public edge

Public traffic for `*.greyrock.io` and `*.cadshosting.com` enters at `public-edge`, the RackNerd VPS, and reaches
`envoy-external` (10.1.25.41) over a dedicated WireGuard tunnel to `office-gw`. Nothing at
home is exposed to the internet except the tunnel's UDP port.

```
client ─► public-edge caddy-l4 :443 / :80 / :22
            │  PROXY v2, raw TCP
            ▼
          public-edge (10.254.45.2) ══ WireGuard ══► office-gw wg-public-edge :51822
                                                      │  forward, no NAT
                                                      ▼
                                   envoy-external 10.1.25.41 :8443 / :8080 / :8022
```

`ingress-ext.greyrock.io` and the `public-edge-*` names point at the VPS through the
`public-edge` DNSEndpoint in `kubernetes/apps/network/external-dns/cloudflare/`.
For cadshosting.com, see [cadshosting.com](#cadshostingcom).

## public-edge

`ansible/public-edge/playbook.yaml`, tag `public-edge`:

- `/etc/wireguard/public-edge.conf`: address `10.254.45.2/32`, MTU 1420, `Table = off`,
  one peer (`office-gw`) with `AllowedIPs = 10.1.25.41/32, 10.1.20.10/32, 10.1.25.21/32`. The endpoint is
  `home-wan.greyrock.io:51822`, a CNAME (the `public-edge` DNSEndpoint) to the router's
  MikroTik cloud DDNS name, `hmm0bddpjam.sn.mynetname.net`, which follows the DHCP WAN address.
- `public-edge-route.service` adds the only routes through the tunnel,
  `10.1.25.41/32`, kerfuffle's `10.1.20.10/32` (Prometheus scraping
  node-exporter on `10.254.45.2:9100`) and the NAS's OpenBao `10.1.25.21/32` (doco-cd's
  secrets, [docker/public-edge/README.md](../../docker/public-edge/README.md#doco-cd-and-openbao))
  `dev public-edge src 10.254.45.2`. With `Table = off`,
  wg-quick installs no routes itself, so the VPS reaches nothing else at home.
- The tunnel is in firewalld's `trusted` zone; office-gw's rules decide what enters it.

Keys are in OpenBao `kv/ansible/public-edge/wireguard-mikrotik`: `private_key` is
public-edge's and `server_public_key` the router's (public-edge's public key follows from its
private key, `wg pubkey`). The playbook reads both with the owner's login.
The router's `public-edge` peer must carry the same `public_key`; public-edge's pair was rotated
on 2026-11-20.

Caddy (`docker/public-edge/03-caddy-l4/`) answers the names in `VPS_LOCAL_HOSTS` itself.
It forwards every other TLS connection on 443 to `10.1.25.41:8443`, every other HTTP
request on 80 to `:8080`, and SSH on 22 to `:8022`. Anything on 443 that is not TLS, and
anything on 22 that is not SSH, is closed at the VPS and never crosses the tunnel. Every hop
carries PROXY v2, so Envoy and Forgejo see the real client address. Host SSH is on 22222.

Requests public-edge makes to the public names arrive at Envoy as `104.168.59.58` from the
host and as `172.18.0.1` (the Docker bridge gateway) from containers.

doco-cd polls the GitHub mirror every 5 minutes. Restarting the `doco-cd` container applies a push
immediately.

## office-gw

The RB5009 (`office-gw`, 10.1.99.1).

- `wg-public-edge`: listen port 51822, MTU 1420, address `10.254.45.1/24`, a single peer
  `public-edge` with `allowed-address=10.254.45.2/32`.
- Input: `wireguard public edge` accepts UDP 51822 from `WAN`, only from 104.168.59.58, above
  `drop all not coming from LAN`. The interface is in no interface list, so everything
  else from it to the router hits that drop.
- Forward: `public edge: public-edge to envoy-external` accepts new TCP to `10.1.25.41`
  ports 8022, 8080 and 8443. `public edge: public-edge doco-cd to NAS OpenBao` accepts new
  TCP to `10.1.25.21` port 443. `public edge: public-edge to niks3 on envoy-internal` accepts
  new TCP to `10.1.25.42` port 443 (the Nix binary cache, for the NixOS host that replaces this
  one; this host does not route it). `public edge: drop everything else` drops the rest from the
  tunnel.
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
| `http` / `https` / `ssh`                   | 80 / 443 / 22      | not accepted   | direct connections to 10.1.25.41 |
| `http-proxy` / `https-proxy` / `ssh-proxy` | 8080 / 8443 / 8022 | required       | public-edge                        |

Each proxy listener has its own ClientTrafficPolicy with `proxyProtocol.optional: false`.
The http-proxy and https-proxy policies strip any incoming `x-forwarded-for`, so the client
address comes only from the PROXY header. `https-redirect` covers `http-proxy` too and
redirects to port 443.

`envoy-external-ingress` (CiliumNetworkPolicy) allows the direct listener, health and
metrics ports from anywhere, and the three proxy ports only from `10.254.45.2/32`. That is
what keeps other hosts from sending forged PROXY headers.

`envoy-external-crowdsec` (SecurityPolicy) sends every HTTP request on `envoy-external`
to the CrowdSec bouncer over ext_authz; see [CrowdSec](#crowdsec). `envoy-internal` has no
such policy.

Forgejo runs `SSH_SERVER_USE_PROXY_PROTOCOL: true`. Its TCPRoute attaches to both `ssh`
and `ssh-proxy`, and the `forgejo-ssh-proxy` BackendTrafficPolicy sends PROXY v2 to the pod.
`forgejo-ingress` allows port 2222 only from `envoy-external` pods, and port 3000 from
anywhere.

## cadshosting.com

cadshosting.com is a second public domain on the same edge, kept unlinked from greyrock.io.
It has its own certificate, and no DNS record points at a greyrock.io name. The VPS address
is the only thing the two share.

- `cadshosting-com` (`shared/certificate-cadshosting-com.yaml`) covers `cadshosting.com`
  and `*.cadshosting.com` in the secret `cadshosting-com-tls`, from the same
  `gts` DNS-01 issuer. The Cloudflare tokens `Cloudflare - Cert Manager` (read from OpenBao
  `kv/cluster/cloudflare-cert-manager`) and `Cloudflare - External DNS` have DNS edit on the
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
`envoy-external`. One LAPI in the cluster holds every decision, and Envoy and the
public-edge, fluxer, resolver-01 and resolver-02 firewalls enforce them.

```
envoy-external access log ─────► agent (DaemonSet) ──┐
public-edge sshd (journald) ───► public-edge agent ──┤
fluxer sshd + Caddy logs ──► fluxer agent ───────────┤
resolver-01, -02 sshd (journald) ► their agents ─────┼─► LAPI (crowdsec/crowdsec) ◄── CAPI + Console blocklists
AppSec (WAF) alerts ─────────────────────────────────┘        │
                                                              ├─► envoy bouncer ─► ext_authz on envoy-external
                                                              ├─► public-edge firewall bouncer ─► iptables/ipset
                                                              ├─► fluxer firewall bouncer ─► iptables/ipset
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
  `192.3.55.67` and the resolvers' public addresses, and replaces the
  Gateway's ext_authz for that route, so a ban on any of them cannot cut it off from LAPI.

### fluxer

- The Fluxer VPS (`docker/fluxer/`, `ansible/fluxer/`). Its agent-only CrowdSec
  container (`01-crowdsec`) parses host sshd from the host journal and Caddy's access logs from
  `/var/log/caddy`, applies `custom/gafam-asn` and the `greyrock/home-wan` whitelist, and sends
  alerts to the cluster LAPI as machine `fluxer`.
- Its firewall bouncer (`04-crowdsec-bouncer`) is a container like public-edge's, including the
  `DOCKER-USER` chain that covers Caddy's and Fluxer's published ports.
- It reaches `crowdsec-lapi.greyrock.io` through public-edge like any other client, and arrives
  as `192.3.55.67` for both the agent and the bouncer. If public-edge or home is down, the
  bouncer keeps its current rules but gets no new decisions.

### Credentials

All in OpenBao `kv/cluster/crowdsec`; the hosts' doco-cd and the cluster's External Secrets
both read it there:

| Field                         | Used by                                                             |
| ----------------------------- | ------------------------------------------------------------------- |
| `password`                    | Console enrollment key (`ENROLL_KEY` on LAPI)                       |
| `bouncer_key_envoy`           | envoy bouncer; registered on LAPI by `BOUNCER_KEY_envoy`            |
| `bouncer_key_public_edge`       | public-edge firewall bouncer; registered by `BOUNCER_KEY_public_edge`   |
| `public_edge_machine_password`  | public-edge agent (`AGENT_PASSWORD` via doco-cd)                      |
| `bouncer_key_fluxer`      | fluxer firewall bouncer; registered by `BOUNCER_KEY_fluxer` |
| `fluxer_machine_password` | fluxer agent (`AGENT_PASSWORD` via doco-cd)                     |
| `bouncer_key_resolver_01`          | resolver-01 firewall bouncer; registered by `BOUNCER_KEY_resolver_01`         |
| `resolver_01_machine_password`     | resolver-01 agent (NixOS, read by its OpenBao Agent)                     |
| `bouncer_key_resolver_02`         | resolver-02 firewall bouncer; registered by `BOUNCER_KEY_resolver_02`       |
| `resolver_02_machine_password`    | resolver-02 agent (NixOS, read by its OpenBao Agent)                    |

Bouncer keys are re-registered from the env vars on every LAPI start. The `public-edge`,
`fluxer`, `resolver-01` and `resolver-02` machines are not: they live in the LAPI database. To add one for the first time,
or again if that PVC is lost:

```
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add public-edge --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.PUBLIC_EDGE_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add fluxer --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.FLUXER_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add resolver-01 --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.RESOLVER_01_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
kubectl -n crowdsec exec deploy/crowdsec-lapi -c crowdsec-lapi -- cscli machines add resolver-02 --password "$(kubectl -n crowdsec get secret crowdsec-secret -o jsonpath='{.data.RESOLVER_02_MACHINE_PASSWORD}' | base64 -d)" -f /dev/null --force
```

### Adding a host

A new VPS reports to LAPI as a machine (its agent) and pulls decisions as a bouncer (its
firewall bouncer). #1226, which added resolver-01 and resolver-02 under their old names natter
and blather, is a complete example. `<host>` is the host's inventory name (`resolver-01`); in
kv keys and secret keys its hyphens become underscores (`<host_>`, `resolver_01`).

1. In OpenBao `kv/cluster/crowdsec`, add `bouncer_key_<host_>` and
   `<host_>_machine_password` (random strings, a new version, with the owner's login). The host
   side and the cluster side both read them from here.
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
   `<host_>_machine_password` in the host's `.doco-cd.yaml` `external_secrets`, and a
   firewall bouncer stack copied from `docker/public-edge/02-crowdsec-bouncer`, with
   `CROWDSEC_BOUNCER_API_KEY` from `bouncer_key_<host_>`.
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
curl -sS -o /dev/null -w '%{http_code}\n' --resolve git.greyrock.io:443:104.168.59.58 https://git.greyrock.io/; ssh -T git@104.168.59.58
```

If connections open and then hang, watch Hubble on the node running `envoy-external`:

```
kubectl -n kube-system exec <cilium pod on that node> -c cilium-agent -- hubble observe --ip 10.254.45.2 --last 25 -o compact
```

A repeating SYN-ACK with no ACK from `10.254.45.2` means `office-gw` is dropping the
tunnel's return path. Check the forward rule order.
