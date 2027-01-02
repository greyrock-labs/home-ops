# Public edge

Public traffic for `*.greyrock.io` and `*.cadshosting.com` enters at `public-edge`, the RackNerd VPS, and reaches
`envoy-external` (10.1.25.41) over a dedicated WireGuard tunnel to `office-gw`. Nothing at
home is exposed to the internet except the tunnel's UDP port.

```
client ─► public-edge Caddy (layer4) :443 / :80
            │  PROXY v2, raw TCP
            ▼
          public-edge (10.254.45.2) ══ WireGuard ══► office-gw wg-public-edge :51822
                                                      │  forward, no NAT
                                                      ▼
                                   envoy-external 10.1.25.41 :8443 / :8080
```

`public-edge.vps.greyrock.io` and `status-public-edge.greyrock.io` point at the VPS through the `public-edge` DNSEndpoint in
`kubernetes/apps/network/external-dns/desec/`.

`ingress-ext.greyrock.io`, which the public routes' names under `greyrock.io` point at, has two addresses, so nothing at home
goes out to the internet and back in for them (`s3.greyrock.io` is the NAS at home, and `cadshosting.com` still goes over the VPS):

- **Public DNS:** the VPS, from the `ingress-ext` DNSEndpoint in the same folder (`dns-scope: external`).
- **At home:** envoy-external (`10.1.25.41`), from the gateway's Service. A network that may not reach that address loses the
  public names: guest Wi-Fi has an accept on the router (`guest: public names`) and in Unleashed, and pods with
  `egress.policy.home.arpa/internet: "true"` are let through by that policy.

Gatus checks the public names through `1.1.1.1`, so it still watches the path over the VPS.

For cadshosting.com, see [cadshosting.com](#cadshostingcom).

## public-edge

public-edge runs NixOS, configured in
[nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md)
(`nixos/hosts/public-edge/`, `nixos/modules/public-edge.nix`, `wg-home.nix`, `crowdsec.nix`, `geo-block.nix`) and
deployed by comin. Its reinstall is nix-config's step 28 runbook (nixos-anywhere).

- The tunnel `wg-home` (systemd-networkd): address `10.254.45.2/32`, MTU 1420, one peer (`office-gw`) with allowed
  IPs `10.1.25.41/32`, k8s-01's `10.1.20.10/32` (Prometheus scraping node-exporter on 9100 and comin on 4243),
  the NAS's OpenBao `10.1.25.21/32` (the OpenBao Agent's logins), envoy-internal `10.1.25.42/32` (niks3, the Nix
  binary cache) and office-gw `10.254.45.1/32`. The endpoint is `home-wan.greyrock.io:51822`, a CNAME (the
  `public-edge` DNSEndpoint) to the router's MikroTik cloud DDNS name, `hmm0bddpjam.sn.mynetname.net`, which follows
  the DHCP WAN address.
- Each allowed IP is a route `dev wg-home scope link src 10.254.45.2`, and nothing else is routed through the tunnel,
  so the VPS reaches nothing else at home. `bao.greyrock.io` and `niks3.greyrock.io` are mapped in `/etc/hosts`, since
  their records are only in the internal zone and the VPS resolves with Quad9.
- `wg-home` is a trusted interface in the NixOS firewall; office-gw's rules decide what enters it. Publicly open:
  TCP 80, 443 (Caddy) and 22 (host SSH).

Keys are in OpenBao `kv/ansible/public-edge/wireguard-mikrotik`: `private_key` is
public-edge's and `server_public_key` the router's (public-edge's public key follows from its
private key, `wg pubkey`). nix-config's install places the private key on the host
(`/var/lib/wireguard/wg-home.key`).
The router's `public-edge` peer must carry public-edge's public key.

Caddy (`services.caddy` with the layer4 module, nix-config `pkgs/caddy-l4`) answers
`status-public-edge.greyrock.io` (Gatus) itself.
It forwards every other TLS connection on 443 to `10.1.25.41:8443`, every other HTTP
request on 80 to `:8080`. Anything on 443 that is not TLS is closed at the VPS and never
crosses the tunnel. Every hop carries PROXY v2, so Envoy sees the real client address.

Requests public-edge makes to the public names arrive at Envoy as `104.168.59.58`.

Caddy's certificate for `status-public-edge.greyrock.io` comes from Google Trust Services with an EAB key in
`kv/hosts/public-edge/google-trust-services-eab` (`kid`, `hmac`), and the ACME account's e-mail in
`kv/shared/public-edge-acme` (`username`). A key binds to the first ACME account registered with it, and the account
lives in Caddy's data directory (`/var/lib/caddy/.local/share/caddy`), so a reinstall that does not carry that
directory over needs a new key first. In fish, with your OpenBao login:

```fish
set -l j (gcloud publicca external-account-keys create --project grey-rock-labs --format=json 2>/dev/null | string collect); and echo $j | jq -e '{kid: .keyId, hmac: .b64MacKey}' | env BAO_ADDR=https://bao.greyrock.io:443 mise x -- bao kv put -mount=kv hosts/public-edge/google-trust-services-eab - >/dev/null; set -e j
```

The command writes a new version only when `gcloud` succeeded and both values are present
(`jq -e` fails on a missing one), so a failed key creation leaves the old version current.
gcloud also prints the new key on stderr; `2>/dev/null` keeps it off the terminal.

## office-gw

The RB5009 (`office-gw`, 10.1.99.1).

- `wg-public-edge`: listen port 51822, MTU 1420, address `10.254.45.1/24`, a single peer
  `public-edge` with `allowed-address=10.254.45.2/32`.
- Input: `wireguard public edge` accepts UDP 51822 from `WAN`, only from 104.168.59.58, above
  `drop all not coming from LAN`. The interface is in no interface list, so everything
  else from it to the router hits that drop.
- Forward: `public edge: public-edge to envoy-external` accepts new TCP to `10.1.25.41`
  ports 8080 and 8443. `public edge: public-edge doco-cd to NAS OpenBao` accepts new
  TCP to `10.1.25.21` port 443 (the OpenBao Agent's logins, despite the name). `public edge: public-edge to niks3 on envoy-internal` accepts
  new TCP to `10.1.25.42` port 443 (the Nix binary cache). `public edge: drop everything else` drops the rest from the
  tunnel.
- No srcnat. Envoy's policy matches on `10.254.45.2`, so the source must arrive unchanged.

**The drop rule must sit below `accept established,related, untracked`.** The accept
rule only matches `connection-state=new`, and v4 forward is otherwise default-accept (see
[router-baseline.md](router-baseline.md)). If the drop sits above the established accept,
the handshake completes and every packet after it is dropped, and connections to the
edge hang with no response.

`10.1.25.41` is a BGP-advertised /32 the router learns from Cilium; traffic to it leaves on
transit (VLAN 4090) toward `office-crs309` with no NAT.

## Cluster

`kubernetes/apps/network/envoy-gateway/gateway/` has `external/`, `internal/` and `shared/`.

`envoy-external` has two sets of listeners:

| Listener                     | Port        | PROXY protocol | Used by                          |
| ---------------------------- | ----------- | -------------- | -------------------------------- |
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
  `gts` DNS-01 issuer, which uses deSEC ([tokens](../platform.md#certificates)).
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
- external-dns (`desec`) has `cadshosting.com` in `domainFilters` and runs with
  `enableGatewayListenerSets: true`. A ListenerSet's target annotation overrides its
  Gateway's, so routes on the ListenerSet get `CNAME ingress-ext.cadshosting.com`.
- `ingress-ext.cadshosting.com` is an A record for the VPS in the `cadshosting-com`
  DNSEndpoint.

A new hostname needs no VPS change. Caddy forwards every TLS name it does not serve itself.

### Adding a cadshosting.com site

Attach the route to the ListenerSet, not to the Gateway:

```yaml
route:
  app:
    labels:
      dns-scope: external # public DNS only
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
curl -s -H 'accept: application/dns-json' 'https://1.1.1.1/dns-query?name=<app>.cadshosting.com&type=A'; curl -sS -o /dev/null -w '%{http_code}\n' --resolve <app>.cadshosting.com:443:104.168.59.58 https://<app>.cadshosting.com/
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

- CrowdSec (`services.crowdsec`, nix-config `crowdsec.nix`) is agent-only. It parses sshd from the journal, applies
  `custom/gafam-asn` and the same `greyrock/home-wan` whitelist as the cluster, and sends alerts to the cluster LAPI
  as machine `public-edge`. Decisions from `gafam-asn` are enforced at Envoy too.
- The firewall bouncer (`services.crowdsec-firewall-bouncer`) pulls decisions from the same LAPI and drops banned
  addresses in iptables. Its key is registered on the cluster's LAPI, not here.
- Both reach LAPI at `crowdsec-lapi.greyrock.io`, an HTTPRoute on `envoy-external`. Its own
  SecurityPolicy, `crowdsec-lapi`, allows only `104.168.59.58`, fluxer's
  `192.3.55.67` and the resolvers' public addresses, and replaces the
  Gateway's ext_authz for that route, so a ban on any of them cannot cut it off from LAPI.

### fluxer

- The Fluxer VPS ([Fluxer](../fluxer.md)), on NixOS. CrowdSec (nix-config `crowdsec.nix`, with
  Caddy's log added in `nixos/modules/fluxer/`) is agent-only: it parses sshd from the journal and
  Caddy's access log from `/var/log/caddy`, applies `custom/gafam-asn` and the `greyrock/home-wan` whitelist, and sends
  alerts to the cluster LAPI as machine `fluxer`.
- Its firewall bouncer (`services.crowdsec-firewall-bouncer`) is the same as public-edge's. Fluxer's
  container shares the host's network, so the bans cover Caddy and the voice ports too.
- It reaches `crowdsec-lapi.greyrock.io` through public-edge like any other client, and arrives
  as `192.3.55.67` for both the agent and the bouncer. If public-edge or home is down, the
  bouncer keeps its current rules but gets no new decisions.

### Credentials

All in OpenBao `kv/cluster/crowdsec` and, for the cluster, in `op://Kubernetes/crowdsec`, with the same keys. The NixOS hosts' OpenBao Agents
read the first, the cluster's External Secrets the second:

| Field                         | Used by                                                             |
| ----------------------------- | ------------------------------------------------------------------- |
| `password`                    | Console enrollment key (`ENROLL_KEY` on LAPI)                       |
| `bouncer_key_envoy`           | envoy bouncer; registered on LAPI by `BOUNCER_KEY_envoy`            |
| `bouncer_key_public_edge`       | public-edge firewall bouncer (NixOS); registered by `BOUNCER_KEY_public_edge`   |
| `public_edge_machine_password`  | public-edge agent (NixOS, read by its OpenBao Agent)                  |
| `bouncer_key_fluxer`      | fluxer firewall bouncer (NixOS); registered by `BOUNCER_KEY_fluxer` |
| `fluxer_machine_password` | fluxer agent (NixOS, read by its OpenBao Agent)                 |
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
firewall bouncer). resolver-01's entries in the files below are a complete example. `<host>` is the host's inventory name (`resolver-01`); in
kv keys and secret keys its hyphens become underscores (`<host_>`, `resolver_01`).

1. In OpenBao `kv/cluster/crowdsec` and in the 1Password item `crowdsec`, add `bouncer_key_<host_>` and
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
5. On the host: nix-config's `nixos/modules/crowdsec.nix` (trait `crowdsec`), as public-edge, fluxer
   and the resolvers use it: an agent that logs in as machine `<host>` with
   `<host_>_machine_password`, and a firewall bouncer with `bouncer_key_<host_>`. Add
   `cluster/crowdsec` to the host's list in `scripts/openbao/nixos_hosts.yaml`.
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
sudo wg show wg-home; ip route get 10.1.25.41
```

The latest handshake should be under two minutes old, and the route should leave via
`wg-home` with `src 10.254.45.2`.

From outside, forcing the VPS address:

```
curl -sS -o /dev/null -w '%{http_code}\n' --resolve auth.greyrock.io:443:104.168.59.58 https://auth.greyrock.io/
```

If connections open and then hang, watch Hubble on the node running `envoy-external`:

```
kubectl -n kube-system exec <cilium pod on that node> -c cilium-agent -- hubble observe --ip 10.254.45.2 --last 25 -o compact
```

A repeating SYN-ACK with no ACK from `10.254.45.2` means `office-gw` is dropping the
tunnel's return path. Check the forward rule order.
