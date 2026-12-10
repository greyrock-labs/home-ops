# Router certificates (acme.sh on the RB5009)

> **Superseded.** `www-ssl` is served by the cluster's `*.internal.greyrock.io` certificate,
> installed by [router-cert-updater-mikrotik](../router-cert-updater-mikrotik/design.md).
> The acme.sh container below is still on the router until it is removed.

`office-gw` gets a real Google Trust Services certificate from a RouterOS container running
acme.sh, validated over DNS-01 against Cloudflare and installed by acme.sh's `routeros`
deploy hook. Renewal is unattended.

Adapted from https://gist.github.com/ergosteur/34a60e4c3c22a1ee399ee15e19026326, which
targets Cloudflare and an older RouterOS container model. The differences are large
enough that the gist should not be followed literally — see *Differences from the
source guide* below.

## Why

`external-dns` talks to the router's REST API, which is served by `www-ssl`. Without a
real certificate that connection needs `MIKROTIK_SKIP_TLS_VERIFY`. A trusted cert on
`www-ssl` removes the exception rather than documenting it.

## Certificate scope

Issued for `greyrock.io` and `*.internal.greyrock.io`, EC P-256.

- **Wildcard, deliberately.** Every non-wildcard name on a public certificate lands in
  the Certificate Transparency logs. `*.internal.greyrock.io` keeps internal hostnames
  out of them.
- **`greyrock.io` is the first `-d`, not `internal.greyrock.io`.** The apex is already in
  CT from the cluster's gateway certificate, so it leaks nothing new; adding
  `internal.greyrock.io` would have put a label there that is not public today.
- **The first `-d` must not be the wildcard.** acme.sh's `routeros` deploy hook
  interpolates the first domain raw into SCP filenames, `/certificate remove [find
  name=...]` expressions, and a `/system script` name. A leading `*` in those breaks.
  A non-wildcard first name with the wildcard as a SAN covers the same names safely.
- The router therefore holds a certificate for `greyrock.io` in parallel with the
  cluster's. GTS has no per-name weekly limit, so independent certificates for one name
  are fine.
- **7 days.** Issued with `--valid-to +7d` and `--days -2`: acme.sh renews two days before
  expiry, or earlier when GTS's renewal window (ARI) says so. Both are saved in the domain
  config as `Le_Valid_To` and `Le_RenewalDays`.

## Credentials

GTS requires an external account binding and a contact address. The router's EAB key is
the `router kid` / `router hmac` fields of 1Password `Docker/Google Trust Services - EAB`; it
binds the account once, at `--register-account`, and is not needed again. The contact is
`acme@greyrock.io`.

Cloudflare, with the same API token cert-manager uses, kept in 1Password. acme.sh's
`dns_cf` reads it from `CF_Token`. With no account or zone ID set, it looks the zone up
itself, so the token needs Zone:Read as well as DNS:Edit.

## As-built

|               |                                                                       |
| ------------- | --------------------------------------------------------------------- |
| Container     | `acme`, image pinned by `router-containers`, see `router-baseline.md` |
| Root dir      | `usb1/acme-root`                                                      |
| Mount list    | `acme` — `usb1/acme` to `/acme.sh`                                    |
| Env list      | `acme`                                                                |
| veth          | `veth-acme`, 10.1.30.3/24, gateway 10.1.30.1, bridge port `pvid=30`   |
| Container DNS | 1.1.1.1 (Cloudflare), so certificates do not depend on home DNS        |
| RouterOS user | `acme`, group `acme`, key-only                                        |
| Bound service | `www-ssl` (443). `www` (80) stays disabled.                           |

VLAN 30 is the container VLAN and is a member of the `LAN` interface list, so input
rule 7 (`drop all not coming from LAN`) does not block the container's SSH to
10.1.30.1. No firewall rule was needed.

One mount, not the gist's two. `/acme.sh` is both `$HOME` and `$LE_CONFIG_HOME` in that
image, so state and SSH keys live under it together and the deploy hook is pointed at
the key explicitly via `ROUTER_OS_SSH_CMD` / `ROUTER_OS_SCP_CMD`.

The `acme` user group is `ssh,ftp,read,write,policy,test`. The hook's own documentation
says ssh/ftp/read/write, but it also adds, runs, and removes a `/system script`, which
needs `policy` and `test`. This is tighter than the gist's `group=full`.

## Differences from the source guide

- `/container mounts add` takes `list=`, not `name=`. `/container add` takes
  `mountlists=`, not `mounts=`.
- `/container envs add` takes `key=`, not `name=`.
- The image's entrypoint is `/entry.sh`. The gist says `/entrypoint.sh`.
- USB paths are `usb1/...`, not `usb1-part1/...`.
- `/container config` is already set (`layer-dir=usb1/pull tmpdir=usb1/pull`). Do not
  re-run step 0.
- `--dns dns_cf` with `CF_Token` only.
- **No `/system scheduler` entry.** `cmd=daemon` makes the image run supercronic against
  a crontab it generates at `/acme.sh/crontab`, firing `acme.sh --cron` four times a
  day. With `start-on-boot=yes` that is the whole renewal mechanism. The gist's step 12
  scheduler is an alternative to daemon mode, not an addition to it.

## Build

Container config, the veth, and the RouterOS user:

```
/file add type=directory name=usb1/acme
/container mounts add list=acme src=usb1/acme dst=/acme.sh
/container envs add list=acme key=CF_Token value="<from 1Password>"
/container envs add list=acme key=ROUTER_OS_USERNAME value="acme"
/container envs add list=acme key=ROUTER_OS_HOST value="10.1.30.1"
/container envs add list=acme key=ROUTER_OS_PORT value="22"
/container envs add list=acme key=ROUTER_OS_SSH_CMD value="ssh -p 22 -i /acme.sh/.ssh/routeros -o UserKnownHostsFile=/acme.sh/.ssh/known_hosts -o StrictHostKeyChecking=accept-new"
/container envs add list=acme key=ROUTER_OS_SCP_CMD value="scp -P 22 -i /acme.sh/.ssh/routeros -o UserKnownHostsFile=/acme.sh/.ssh/known_hosts -o StrictHostKeyChecking=accept-new"
/interface veth add name=veth-acme address=10.1.30.3/24 gateway=10.1.30.1
/interface bridge port add bridge=bridge interface=veth-acme pvid=30
/user group add name=acme policy=ssh,ftp,read,write,policy,test
/user add name=acme password="" group=acme comment="acme.sh cert deploy"
/container add name=acme remote-image=neilpang/acme.sh:latest hostname=acme interface=veth-acme mountlists=acme envlist=acme root-dir=usb1/acme-root dns=1.1.1.1 entrypoint="/entry.sh" cmd="daemon" logging=yes start-on-boot=yes comment="acme.sh cert automation"
/container start [find name="acme"]
```

Key generation, inside `/container shell [find name="acme"]`:

```
mkdir -p /acme.sh/.ssh
chmod 700 /acme.sh/.ssh
ssh-keygen -t ed25519 -f /acme.sh/.ssh/routeros -N ""
cp /acme.sh/.ssh/routeros.pub /acme.sh/routeros.pub
```

The `cp` matters: RouterOS will not reliably list a dot-directory, and the import below
takes a path.

```
/user ssh-keys import user=acme public-key-file=usb1/acme/routeros.pub
```

Issue and deploy, inside the container shell:

```
acme.sh --set-default-ca --server google
acme.sh --register-account --server google -m acme@greyrock.io --eab-kid <router kid> --eab-hmac-key <router hmac>
acme.sh --issue --server google --dns dns_cf --dnssleep 120 --keylength ec-256 -d greyrock.io -d "*.internal.greyrock.io" --valid-to +7d --days -2
acme.sh --deploy -d greyrock.io --ecc --deploy-hook routeros
```

A new EAB key (`gcloud publicca external-account-keys create`) is needed only if the
account under `/acme.sh/ca/dv.acme-v02.api.pki.goog/` is lost.

`--dnssleep 120` replaces acme.sh's DNS propagation check, which does not complete in
this environment. The flag is saved into the domain config, so renewals inherit it and
behave the same way. This is settled configuration, not a workaround awaiting a fix.

`--ecc` is required on every operation after issuance — the certificate lives in
`greyrock.io_ecc`, and without the flag acme.sh looks in the RSA directory and reports
the domain as unknown.

Finally:

```
/ip service enable [find name="www-ssl"]
```

## Verifying

Before issuing, from the container shell — this catches a bad key, no route out, or
a stale Cloudflare token before a failed attempt:

```
ssh -i /acme.sh/.ssh/routeros -o UserKnownHostsFile=/acme.sh/.ssh/known_hosts -o StrictHostKeyChecking=accept-new acme@10.1.30.1 "/system identity print"
curl -sI https://dv.acme-v02.api.pki.goog/directory | head -1
curl -s -H "Authorization: Bearer $CF_Token" https://api.cloudflare.com/client/v4/user/tokens/verify
```

The first also seeds `known_hosts`, which `ROUTER_OS_SSH_CMD` points at. Without it the
deploy hook stalls on host-key confirmation.

After deploying:

```
/certificate print where common-name~"greyrock.io"
/ip service print where name="www-ssl"
```

Want `K` (private key present) and `T` (trusted) on `greyrock.io.cer_0`, both SANs, and
the service enabled and bound to it. The GTS chain imports as three certificates: the
leaf as `greyrock.io.cer_0`, then `WR1` and `GTS Root R1` as `greyrock.io.cer_1` and `_2`,
which the hook removes itself on the next renewal.

Renewal settings persist in the domain config and are what cron replays:

```
grep -E "Le_DeployHook|Le_DNSSleep|Le_API|Le_Keylength|Le_Valid_To|Le_RenewalDays" /acme.sh/greyrock.io_ecc/greyrock.io.conf
cat /acme.sh/crontab
```

## Verified

The move to GTS (register, issue with `--valid-to +7d --days -2`, deploy) left
`greyrock.io.cer_0` from `WR1` with both SANs and `KLT`, bound to `www-ssl`, and a request
from the container to `https://office-gw.internal.greyrock.io` verified.

With Let's Encrypt, renewal was exercised with `acme.sh --renew -d greyrock.io --ecc --force`: a new
certificate issued, the saved `Le_DeployHook` fired without a TTY, four certificates and
one key imported, and the `www-ssl` binding survived the hook's remove-and-reimport.

acme.sh picks the next renewal from the CA's ARI window when that is earlier than the
pinned two days before expiry, so the scheduled date comes from the CA and moves between
runs.

`external-dns` reaches the router at `https://office-gw.internal.greyrock.io` with no
`MIKROTIK_SKIP_TLS_VERIFY`. Verified from inside the cluster: the name resolves through
CoreDNS and curl returns an HTTP status without `-k`.

## Files on the USB stick

- **Files copied in over SCP land as UID 65534, mode 600**, and the container's root
  cannot read them. Anything acme.sh must read has to be written from inside the
  container, for example by pulling it with `scp` as the `acme` user.
- **`/certificate import` deletes the key file it imports.** Never import from
  `usb1/acme/...` directly; acme.sh needs `greyrock.io_ecc/greyrock.io.key` for every
  deploy.
- Commands run in the container non-interactively with
  `/container shell [find name=acme] cmd="..." no-sh`.
