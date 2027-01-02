# Kubernetes platform

The layers under every application in the cluster, from the node up. Application-specific
notes live with each application under `kubernetes/apps/`.

## Node and operating system

- One node, `k8s-01` (`10.1.20.10`), running Talos as a control plane that also runs
  workloads. The cluster is `home-ops`; the API is `https://k8s.internal.greyrock.io:6443`.
- A second node, `k8s-02` (`10.1.20.31`, Intel NUC), is a worker only: no etcd, labelled
  `greyrock.io/workload=ci` and tainted `greyrock.io/workload=ci:NoSchedule` so that only
  pods that select and tolerate it run there, plus one of the two BIND secondaries, which tolerate any
  `greyrock.io/workload` taint so that they never share a node. Talos sits on its NVMe. Its SATA SSD holds the
  `EPHEMERAL` volume (containerd data and image layers, capped at 150GiB) and, in the rest of the
  disk, a miroir pool, so `miroir-local` volumes work there as on `k8s-01`. Cilium BGP skips
  it; the router peers only with the control plane.
- A third node, `k8s-03` (`10.1.20.33`, Minisforum M1 Pro-125H), is Scrypted's detection
  worker, labelled and tainted `greyrock.io/workload=scrypted` the same way. Its image comes from
  its own schematic, `nodes/workers/k8s-03.schematic.yaml` (Intel microcode, `i915`,
  `intel-npu`), not the shared `schematic.yaml`. `kube-system/intel-npu-plugin` exposes its NPU as
  `npu.intel.com/accel`, and `intel-gpu-resource-driver` tolerates it so its iGPU can be claimed.
  Talos and `EPHEMERAL` share its one NVMe; it has no miroir pool. Cilium BGP skips it too.
- Versions are pinned in [`kubernetes/talos/version.yaml`](../kubernetes/talos/version.yaml)
  (Talos and the kubelet, both updated by Renovate). Check the specific Talos release's
  support matrix before changing the Kubernetes version.
- Configuration is templated: `kubernetes/talos/cluster.yaml.j2` for everything shared,
  `controlplane.yaml.j2` or `workers.yaml.j2` per role, `kubernetes/talos/nodes/<role>/<node>.yaml.j2`
  per node, and
  `schematic.yaml` for the Talos image (a node may have its own,
  `nodes/<role>/<node>.schematic.yaml`). Templates hold `op://Infrastructure/talos-machine-secrets/<key>`
  references, which `op inject` resolves when they are rendered (the owner's 1Password login; agents cannot read that vault).
- <a id="secure-boot-and-disk-encryption"></a>Secure Boot and disk encryption: every node boots Talos' signed image. STATE, EPHEMERAL, the miroir
  pools and the NVR drives are LUKS2; the EFI and META partitions are not encrypted. Key slot 0 is the TPM, which unlocks only
  while Secure Boot is on with the enrolled keys, and on every volume but STATE it is also locked to STATE, so the TPM does not
  open them for a node with a replaced STATE. On k8s-01, EPHEMERAL, the miroir pool and the NVR drives have a second slot, a
  recovery passphrase that needs neither the TPM nor STATE; the workers hold nothing to keep and have none
  ([before a BIOS update](runbooks.md#before-a-bios-update-on-a-talos-node),
  [when a TPM stops unlocking](cluster-rebuild.md#a-nodes-tpm-no-longer-unlocks-its-disks)). miroir's pools therefore sit on
  `/dev/mapper/luks2-r-miroir`. The keys enrolled include Microsoft's, for the option ROMs of the GPU and network cards.
- Networking on the node: an active-backup bond with jumbo frames, VLAN interfaces for Internal
  (10) and Cameras (60), and dns-01 and dns-02 as resolvers.
- Recipes: `just talos …` (render, apply, upgrade Talos, upgrade Kubernetes, reset, shutdown).
  Each asks for confirmation.

## Bootstrap

`just k8s-bootstrap cluster` (`kubernetes/bootstrap/mod.just`) builds the cluster from bare
Talos nodes, in this order:

1. Apply Talos configuration and bootstrap etcd. Rendering it needs the owner's
   1Password login.
2. Fetch a kubeconfig.
3. Apply the CRDs the apps need before Flux exists (`helmfile/crds.yaml`: Envoy Gateway,
   Grafana Operator, kopiur, kube-prometheus-stack, snapshot-controller).
4. Write the DNS records of the NixOS hosts' services (`bao`, `s3`, `registry`, ...) as nix-config's DNSEndpoint, before
   external-dns can delete them as orphans ([why](cluster-rebuild.md#6-merge-and-bootstrap-k8s-01)).
5. Write 1Password Connect's credentials to the cluster, from the owner's 1Password ([Secrets](#secrets)).
6. Install the minimum to run Flux (`helmfile/apps.yaml`): Cilium, CoreDNS, cert-manager,
   External Secrets, Flux Operator and the Flux instance.

From there Flux installs everything else from Git ([the whole procedure](cluster-rebuild.md)). The recipe takes the nodes from
`kubernetes/talos/nodes/`, workers included, and writes them to the Talos client configuration. That lists all nodes, so a
`talosctl` command without `-n` acts on every one of them: always name the node.

Cilium's release is not waited for as a whole, only its DaemonSet: `hubble-relay` needs cluster DNS, and CoreDNS comes after it.

Every Kustomization under `kubernetes/apps` has `retryInterval: 2m`, from `kubernetes/flux/cluster/ks.yaml`; the two that other
Kustomizations create (`pocket-id-provision`, `nix-config-dns`) set it themselves. The root `flux-system` one is Flux Operator's and
retries at its own interval of 10 minutes. Without it a failed health check waits for
the interval of 1 hour, and so does everything that depends on it.

Only Connect's Secret is applied from outside Git and the store ([Secrets](#secrets)). Restoring data afterwards is covered in
[Restoring from B2](backups/restore-from-b2.md). The CronJob `openbao-kv-purge` logs in to OpenBao with a Kubernetes token, so
after a rebuild with a new cluster CA the owner runs `scripts/openbao/apply.py roles`.

## Flux

- The Flux Operator (`kubernetes/apps/flux-system/flux-operator/`) runs a `FluxInstance`
  (`flux-instance/`) that syncs `kubernetes/flux/cluster` from GitHub. See
  [How things operate](operations.md) for how a merge reaches it.
- `kubernetes/flux/cluster/ks.yaml` applies `kubernetes/apps/` and gives every HelmRelease the
  same install and upgrade defaults. A separate Kustomization applies the
  pod security baseline (`kubernetes/flux/cluster/pod-security-baseline/`).
- Layout: `kubernetes/apps/<namespace>/kustomization.yaml` lists the namespace's apps and sets
  the namespace of their Flux Kustomizations. Each app has a `ks.yaml` (its Flux
  Kustomization, which sets `targetNamespace`) and an `app/` directory with the HelmRelease and
  its `ocirepository.yaml`. Most apps use the app-template chart. New apps follow the
  [add-app skill](../.agents/skills/add-app/SKILL.md).
- CI renders the whole tree with `flate` for every PR that changes it; see
  [How things operate](operations.md).
- Flux errors go to Alertmanager through `kubernetes/components/flux-alerts/`.

## Networking

- **Cilium** (`kube-system/cilium/`) is the CNI with kube-proxy replacement, native routing
  (pod CIDR `10.244.0.0/16`, masqueraded to the node address), the bandwidth manager and
  Hubble.
- **Load balancer addresses** come from `10.1.25.0/24` (`cilium/config/pool.yaml`). Cilium
  announces them over BGP (`cilium/config/l3.yaml`, local ASN 64514) to `office-crs309`
  (`10.1.20.1`) and `office-gw` (`10.255.0.1`). The pool is not a VLAN.
- **Egress policy** (`cilium/netpols/`): by default a pod may reach anything. A pod that carries
  one of the `egress.policy.home.arpa/…` labels opts into a restricted mode: only DNS, plus
  `internet: "true"` for the internet and `envoy-external` (our own public
  names), `kube-api: "true"` for the API server, and `block-all: "true"` for nothing else. Apps
  add their own `CiliumNetworkPolicy` for anything more specific.
- **Ingress policy**: the observability workloads (Prometheus, Alertmanager, Grafana,
  VictoriaLogs, the exporters, kromgo and Gatus) and Pocket ID each have an ingress
  `CiliumNetworkPolicy` that lists their callers. A new consumer of, say, the Prometheus or
  Alertmanager API is dropped until it is added to that app's policy. Pocket ID accepts only
  `envoy-external` (`auth.greyrock.io`), its operator and Prometheus, so OIDC clients must use the hostname,
  not the in-cluster service.
- **Multus** (`network/multus/`) attaches a second interface on the Internal or Cameras VLAN
  (`multus/networks/`) for apps that must sit on it directly: Scrypted and Bambuddy.
- **CoreDNS** (`kube-system/coredns/`) serves cluster DNS.

## Gateways and routes

Envoy Gateway (`network/envoy-gateway/`) runs two Gateways:

| Gateway          | Address      | Serves                                                         |
| ---------------- | ------------ | -------------------------------------------------------------- |
| `envoy-internal` | `10.1.25.42` | LAN-only routes. The Guest network gets 403 on everything except the Wi-Fi voucher portal. |
| `envoy-external` | `10.1.25.41` | Public routes, reached through `public-edge` ([Public edge](network/public-edge.md)). Checked by the CrowdSec bouncer; public sites stay up if the bouncer is down. `*.cadshosting.com` attaches to its own ListenerSet. |

The shared `ClientTrafficPolicy` raises the HTTP/2 upload windows to 2 MiB per stream and 8 MiB per connection. With Envoy
Gateway's default of 64 KiB per stream, one upload over Wi-Fi reached about 16 MiB/s. The listeners behind `public-edge` have their own policies and keep the default.

Apps publish an `HTTPRoute` against one of them. external-dns (`network/external-dns/`) has four
instances. `externaldns-technitium` writes the names for home to Technitium: routes, the gateways' Services and `DNSEndpoint`s.
`externaldns-desec` writes `envoy-external` routes and `DNSEndpoint`s to public DNS at deSEC. `externaldns-bind` (routes and
Services) and `externaldns-bind-crd` (`DNSEndpoint`s) write the same names as the first one to
[BIND in the cluster](network/dns-dhcp.md#bind-in-the-cluster), which no client uses yet.

The label `dns-scope` says where a name is published. Without it the name is published nowhere.

| `dns-scope` | At home (Technitium, BIND) | Public DNS (deSEC)                       |
| ----------- | -------------------------- | ---------------------------------------- |
| `internal`  | yes                        | no                                       |
| `external`  | no                         | yes; a route also needs `envoy-external` |
| `shared`    | yes                        | yes; a route also needs `envoy-external` |
| none        | no                         | no                                       |

A Service's name is published at home only, so its label is `internal` or `shared`.

It goes on every `HTTPRoute` with a hostname, every `DNSEndpoint` and every Service with an external-dns hostname (the gateways' get
it from the `EnvoyProxy`): in `metadata.labels`, or in app-template's `route.<name>.labels`. A chart may have another value for it, or
none (NetBox: a post-renderer). The CI job `flate` fails a pull request in which one of them has no label. Every
instance has `policy: sync`, so a name whose label goes loses its record.

`cadshosting.com` is `external`: no DNS server at home has that zone.

A route whose name nix-config also publishes needs the label `dns-scope: external`: the Technitium and BIND instances skip it
(`labelFilter`), so nix-config's record stands at home, and public DNS still has the route. With another label external-dns
warns about the conflict every minute, and between two CNAMEs it may take the route's. The CI job `DNS conflicts with
nix-config` fails a pull request that forgets it.

The names of the NixOS hosts' services are declared beside each service in nix-config
([its docs](https://github.com/greyrock-labs/nix-config/blob/main/docs/dns-records.md)), which generates one
`DNSEndpoint` from them in `kubernetes/dns/`. Flux reads that folder only, from nix-config on GitHub (GitRepository
`nix-config`, Kustomization `nix-config-dns`, in `network/external-dns/technitium/`), so whatever is merged there is applied
here. A push reaches Flux through the Receiver `nix-config` on `flux-webhook.greyrock.io`
([its secret](apps.md#network)); the hourly interval is the fallback.

## Certificates

cert-manager (`cert-manager/`) issues Google Trust Services certificates with DNS-01 through one `ClusterIssuer`, `gts`. Its
solver is deSEC, through `cert-manager-webhook-desec`. Its external account binding key is in
`op://Kubernetes/google-trust-services-eab/hmac_2027` (`hmac` in the `cert-manager-gts-secret` Secret; the
key ID is in the issuer). `enableDurationFeature` sends each Certificate's `duration` to GTS as
the lifetime: 6 days (`144h`) for the gateway certificates, 90 days for
`*.internal.greyrock.io`. The gateways use wildcard certificates for `greyrock.io` and
`cadshosting.com`. `*.internal.greyrock.io` is issued in the cluster
(`network/internal-greyrock-io-cert/`) and pushed to hardware that can't do ACME itself by the
certificate-updater CronJobs listed in the [docs index](README.md#3-public-edge-and-certificates).

The hosts get their certificates themselves: public-edge and
fluxer (Caddy, `acme_ca`/`acme_eab`, TLS-ALPN) and nas, dns-01, dns-02, resolver-01 and resolver-02 (Caddy, DNS-01 on
deSEC, `*.greyrock.io`), all from Google Trust Services
(`https://dv.acme-v02.api.pki.goog/directory`). Let's Encrypt allows only five certificates a
week for the same set of names, and five hosts each requesting `*.greyrock.io` used that up
after one key change and two rebuilds; GTS publishes only per-project hourly quotas. GTS
requires a contact address (`public-edge-acme.yaml` in the
sops files of public-edge and fluxer) and an external account binding: each host has its own key, `kid` and `hmac` in nix-config's
`secrets/<host>/google-trust-services-eab*.yaml`, for dns-01 and dns-02 in OpenBao `kv/hosts/<host>/google-trust-services-eab-caddy`. A key binds one ACME account
once and expires 7 days after it is created unused, so a rebuilt host whose account is lost
needs a new key (`gcloud publicca external-account-keys create`). Caddy cannot
request a lifetime, so these certificates get GTS's default.

Credentials without a name at their issuer:

| Credential | Issuer | Stored at | Used by |
| --- | --- | --- | --- |
| EAB key, known by the key ID in `issuers/gts.yaml` | Google Cloud, project `grey-rock-labs` (`gcloud publicca`); it binds one ACME account and cannot be used again | `op://Kubernetes/google-trust-services-eab/hmac_2027` | cert-manager, ClusterIssuer `gts` |
| k8s-01's disk recovery passphrase | None, random; revoked by removing key slot 1 from the volumes | `op://Infrastructure/talos-machine-secrets/K8S_01_DISK_RECOVERY_PASSPHRASE` | Talos on k8s-01, LUKS slot 1 of EPHEMERAL, `miroir`, `nvr-0`, `nvr-1` |

The deSEC tokens. Each may write only what is listed, but like every deSEC token it can read all zones of the account:

| Name at the issuer | Issuer | Stored at | Used by | May write |
| --- | --- | --- | --- | --- |
| `cert-manager` | deSEC, Token Management | `op://Kubernetes/desec-cert-manager/token` | cert-manager, through its webhook | TXT `_acme-challenge` in `cadshosting.com` and `greyrock.io`, and `_acme-challenge.internal` in `greyrock.io` |
| `external-dns` | deSEC, Token Management | `op://Kubernetes/desec-external-dns/token` | external-dns (`externaldns-desec`) | A, AAAA, CNAME and TXT in `cadshosting.com` and `greyrock.io`, except TXT at the zone name itself and at `_dmarc` |
| `home-assistant` | deSEC, Token Management | `op://Infrastructure/home-assistant-desec/token`, entered in the app's options | Home Assistant's Let's Encrypt app (`dns-desec`, `propagation_seconds: 300`) for `*.internal.greyrock.io` | TXT `_acme-challenge.internal` in `greyrock.io` |

The hosts' own tokens (`caddy - <host>`) are recorded in
[nix-config](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md#caddys-desec-tokens).

CAA records on `greyrock.io` and `cadshosting.com` (added by hand at the DNS provider) allow
`letsencrypt.org` (still used by the Home Assistant Let's Encrypt app) and `pki.goog`.

TLS policy: every proxy we run accepts TLS 1.3 only and prefers the X25519MLKEM768 hybrid
post-quantum key exchange, falling back to X25519 and P-256. That covers the Envoy Gateway
ClientTrafficPolicies, and the `tls` block
on each Caddy site. The gateway certificates use ECDSA P-384 keys. `*.internal.greyrock.io` stays RSA 2048 with a 90-day lifetime,
because the devices the updater jobs push it to can't use anything newer.

SSH policy: the NixOS hosts (nas, tailscale-exit-01, dns-01, dns-02, resolver-01, resolver-02, public-edge, fluxer) allow only the
hybrid post-quantum key exchanges (`mlkem768x25519-sha256`, `sntrup761x25519-sha512` and its older name
`sntrup761x25519-sha512@openssh.com`), set in [nix-config](https://github.com/greyrock-labs/nix-config).

## Public zones

All seven domains are registered at Porkbun and served by deSEC (`ns1.desec.io`, `ns2.desec.org`), signed with DNSSEC:

| Zone | Holds | Written by |
| --- | --- | --- |
| `greyrock.io`, `cadshosting.com` | Services and mail | external-dns, the certificate clients above, and by hand |
| `undercovermail.org`, `bonksquad.com`, `doonga.net`, `doonga.org`, `doonga.info` | Mail only | By hand |

- **Records made by hand** (mail, CAA, SPF, DMARC, SRV, Nabu Casa's `home`) exist only at deSEC. external-dns leaves them alone: it
  changes only names that carry its ownership TXT record. The DMARC records of all zones are `p=reject` without a
  reporting address (`rua`), so nobody receives reports.
- **Nameservers and DS** are set at Porkbun. Its API refuses nameserver changes for `greyrock.io`, the domain of the account's own
  e-mail address, so those are made on its web page. Its API lists one DS per key tag; the web page shows both digests.
- **Moving a zone to other nameservers:** remove the DS first and wait until resolvers have dropped it. Add the new DS only once
  resolvers give the new nameservers; one that still has the old ones cached answers SERVFAIL.
- **How long changes take:** a new record reaches both servers after about 95 s. deSEC's shortest TTL is 900 s, and a "no such name"
  answer is cached for 300 s. A DNS-01 certificate therefore takes about 5 to 7 minutes, and up to 15 more when an earlier attempt's
  challenge is still cached.
- **Forced renewals go one at a time:** cert-manager and five hosts share the name `_acme-challenge.greyrock.io`, and two at the same
  moment can overwrite each other's challenge. Normal renewals retry.
- **Checking from home:** port 53 is intercepted, except on VLAN 20, so use `dig` on `nas`, a VPS, or DNS over HTTPS. A resolver can
  give different answers in different places while old ones are cached: compare the NAS and a VPS.

## Secrets

Every app secret is an `ExternalSecret`; values never appear in Helm values or in Git. External
Secrets (`external-secrets/`) reads the 1Password vault `Kubernetes`, and no other, through the `ClusterSecretStore` `onepassword`
(`external-secrets/onepassword/`) and a 1Password Connect server in the cluster: `key` is the item, `property` the field. PushSecrets write
to the same vault. In these documents `op://Kubernetes/<item>/<field>` names a value. Each item's notes say who issued it, under which name, and what uses it.
Agents: [onepassword.instructions.md](../.agents/instructions/onepassword.instructions.md).

The cluster's values were copied from OpenBao on 2027-01-02, compared by hash: `kv/cluster/<name>` and `kv/cluster-push/<name>` became the item `<name>`.
Nothing in the cluster reads or writes application secrets in OpenBao any more. Of the hosts only dns-01 and dns-02 do, until they are replaced
([the plan, step 12](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/dns-redesign-plan/step-12-openbao-off.md)).

- **Two values the cluster makes for the NAS** are copied by hand: the Pocket ID clients of RustFS and Zot. Pocket ID Operator keeps them in the Secrets
  `rustfs-oidc-credentials` and `zot-oidc-credentials` (`auth`), and the NAS has them in nix-config's `secrets/nas/pocket-id-rustfs.yaml` and
  `pocket-id-zot.yaml`. They change only when a client is made anew. Then, in a nix-config checkout (bash, with `KUBECONFIG` set to
  this repository's `kubeconfig`), and by pull request:

  ```bash
  set -o pipefail
  f=secrets/nas/pocket-id-rustfs.yaml
  kubectl -n auth get secret rustfs-oidc-credentials -o json | jq '.data | {client_id, client_secret} | map_values(@base64d)' |
    nix shell nixpkgs#sops -c sops encrypt --filename-override $f --output $f /dev/stdin
  ```
- **Five items are also in nix-config**, because hosts read values of them too: `crowdsec`, `gatus`, `gatus-fluxer-backup-heartbeat`, `pushover` and
  `pushover-gatus`. Change them in the item and in `secrets/<host>/<name>.yaml` of each host that has the file
  ([nix-config, "What the VPSs read"](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/README.md#what-the-vpss-read)).
- **RustFS's keys for the cluster** are the items `rustfs-s3-*`. nix-config's `scripts/rustfs-setup.sh` makes them there.

Deleting an item does not delete the Secret made from it: External Secrets reports an error and keeps the last value. To retire one credential,
revoke it at its issuer, remove its entry in the ExternalSecret and what uses it, and see that its key is gone from the Secret and the others are
there. Remove the ExternalSecret only when nothing needs the whole Secret, and see that the Secret is gone.

Connect cannot fetch its own login, so the Secret `onepassword-connect-secret` is not in Git and Flux does not manage it. The owner
writes it with `just k8s-bootstrap onepassword`, which reads both parts with his `op`; a rebuild does the same. Run it again after
replacing either part; Reloader then restarts Connect.

| Name at the issuer | Issuer | Stored at | Used by |
| --- | --- | --- | --- |
| Connect server `home-ops-connect` (credentials file) | 1Password, Developer > Connect servers | 1Password, vault Infrastructure, `home-ops-connect Credentials File` | Connect |
| Token `home-ops-connect` of that server, for the vault `Kubernetes` alone | the same page | 1Password, vault Infrastructure, `home-ops-connect Access Token: home-ops-connect` | the store `onepassword` |

## Storage

- **Volumes:** miroir (`miroir-system/miroir/`) provides the storage classes `miroir-local`
  (the default for app volumes) and `miroir-replicated`.
- **NFS:** media and documents live on `nas` (`/mnt/tank/media`,
  `/mnt/tank/apps/paperless`) and are mounted over NFS by the media, download and paperless
  apps. The zeroscaler component scales such apps to zero while the NFS probe fails, and back
  to one when it recovers.
  The NAS maps every access to one user per share: `2000:2000` for media, `2001:2001` for
  `paperless`, whose container runs as the same user.
- **Snapshots:** snapshot-controller (`kube-system/snapshot-controller/`) for CSI snapshots.
- **Backups:** kopiur snapshots every app volume to S3 on `nas`; see
  [Storage and backups](README.md#5-storage-and-backups).

## Databases

CloudNativePG (`database/cloudnative-pg/`) runs one PostgreSQL cluster per app that needs one:
kritika, NetBox, Unimus and Miniflux at the time of writing. Apps include the
`kubernetes/components/cnpg/pgNN` component for their PostgreSQL major (`pg18` today; `pg19`
is ready but unused), which brings the cluster, its object store, a nightly base backup and a
pod monitor. The PostgreSQL and extension images come from the `ClusterImageCatalog` in
`database/cloudnative-pg/catalog/`, refreshed by hand from the published catalog; changing it
restarts every cluster. An app that needs vectors also includes `cnpg/pgvector` or `cnpg/vchord`. A major upgrade means pointing the app's `ks.yaml` at the next `pgNN` directory,
which also gives it a new `-pgNN` archive prefix; the directory comments explain why. Read the existing configuration and the
`just k8s seed-cnpg` recipe before changing how a cluster bootstraps or recovers.

## Shared components

Kustomize components in `kubernetes/components/`, included from an app's `ks.yaml`:

| Component     | Adds                                                                 |
| ------------- | -------------------------------------------------------------------- |
| `namespace`   | The namespace itself, used by every namespace directory              |
| `cnpg`        | A PostgreSQL cluster with backups (`pg18`, `pg19`), plus the `pgvector` and `vchord` extension add-ons |
| `kopiur`      | Volume backup and restore for the app's PVC                          |
| `valkey`      | A Valkey instance for the app                                        |
| `gpu`         | A claim on the Intel GPU (dynamic resource allocation)               |
| `zeroscaler`  | Scale to zero while a dependency (by default NFS) is unavailable     |
| `flux-alerts` | Flux error alerts to Alertmanager                                    |

## Workload security

- **Pod security:** a `MutatingAdmissionPolicy` labels every namespace except the Kubernetes
  system ones to enforce the `baseline` Pod Security Standard. A namespace labelled
  `pss.policy.greyrock.io/baseline: audit` gets audit mode instead.
- **gVisor** (`kube-system/gvisor/`) is available as a runtime class for untrusted workloads,
  such as kritika's review runners.
- **CrowdSec** (`crowdsec/`) runs the local API and the bouncer for `envoy-external`; the VPSs
  (`public-edge`, `fluxer`, `resolver-01`, `resolver-02`) report to it and pull its decisions. See
  [CrowdSec](network/public-edge.md#crowdsec).
- **Pocket ID** (`auth/pocket-id-operator/`) provides single sign-on at
  `auth.greyrock.io`. `pocket-id-operator` runs the operator; `pocket-id-instance` runs the
  `PocketIDInstance` with SQLite and its uploads on the volume `pocket-id` (hourly kopiur
  snapshots). Prometheus scrapes both, and the operator chart brings the alerts. Its
  encryption key is
  `op://Kubernetes/pocket-id` (`encryption_key`).
  Users, and groups in the namespace of the app they are for, are in the private GitHub repository `greyrock-labs/pocket-id-provision`,
  which Flux pulls with the read-only deploy key `flux-pocket-id-provision`, stored at
  `op://Kubernetes/github-pocket-id-provision-flux` (`private_key`). A push to it reaches Flux through the Receiver `pocket-id-provision` (token
  `op://Kubernetes/pocket-id-provision-webhook`, `token`), served on `flux-webhook.greyrock.io` like
  the home-ops one; each client sits beside its app, and the OpenBao client in
  `pocket-id-operator/instance/`. The owner's OpenBao login (`scripts/openbao/`) goes through it. Miniflux, Nextcloud, Grafana, NetBox, Miru, Silo, Kritika, and Zot and RustFS's Console (both on the NAS) sign in through it; the NAS has copies of those two clients' credentials ([Secrets](#secrets)).
  It sends mail, including login codes, through SMTP2GO as `no-reply@greyrock.io`, with its own SMTP user
  `greyrock-pocket-id` (issued and revoked in SMTP2GO, Sending > SMTP Users; password in `op://Kubernetes/pocket-id-smtp2go`, `password`). Non-admin
  users must verify their email address before they can use it.
- **kguardian** (`kguardian/`) profiles workloads (network traffic, syscalls, images).
- **openbao-kv-purge** (`security/openbao-kv-purge/`) hard-deletes OpenBao KV paths soft-deleted
  more than 30 days ago, daily. [README](../kubernetes/apps/security/openbao-kv-purge/README.md)

## Other cluster services

`kube-system` also runs metrics-server, the Intel GPU resource driver and k8tz (time zone
injection). `system` runs the descheduler, Reloader (restarts workloads when their secrets or
config maps change), kopia, kopiur and offsite-sync.
