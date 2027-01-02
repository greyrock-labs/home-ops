# Network build generators

Scripts that produce the switch and router build configs. They hold the port maps
and conventions described in [switch-baseline.md](../switch-baseline.md) and
[router-baseline.md](../router-baseline.md). [NetBox](https://netbox.greyrock.io) is the
source of truth for that data; when a port moves, update NetBox and the data here together,
so a rebuilt device comes out the same as the running one. None of them emit secrets.

| Script             | Output                                                     | Usage                                                                                               |
| ------------------ | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `gen_icx.py`       | FastIron 10.0 CLI config for one ICX8200                   | `gen_icx.py <office\|gameroom\|garage>-<c08zp\|c08pf> <out.txt>`                                    |
| `gen_crs309.py`    | RouterOS import for one CRS309 (office also routes 10/20)  | `gen_crs309.py <office\|gameroom\|garage> <out.rsc>`                                                |
| `gen_office_gw.py` | RB5009 base import (not the running config, see below)     | `gen_office_gw.py <out-main.rsc> <out-stage4-ipv6.rsc>`                                             |

## Building a device

- **ICX:** console bootstrap first (static `ve 99` address, `todd.pub` from TFTP; see
  switch-baseline.md), then paste the generated config over SSH. `jumbo` needs a reload, then
  `ip mtu 9198` on `ve 99`.
- **CRS309:** netinstall the RouterOS version the other switches run (NetBox `firmware`) from the RB5009 (switch-baseline.md, "CRS309 netinstall from the
  RB5009"), then `/import` the generated file, dry run first
  (`/import file-name=<file> dry-run verbose=yes`). The import adds a `bench` 192.168.88.x
  address for the build; remove it once the switch is in its rack.
- **RB5009:** restore from the router's own config, not the generator. Config history is
  Unimus's job: it backs up every switch and the router (export with secrets, every version,
  diffs) into its PostgreSQL database; import an export on a no-defaults router on the same
  RouterOS version. An export lacks local user passwords, certificates and SSH host keys; no
  binary backup is kept. `gen_office_gw.py` generates a base import that
  differs from the running router; it is not needed for a restore.

Generated output goes outside the repo; it is reproducible from these scripts.

## Comparing a DNS zone

`compare_zone.py` asks one or more nameservers for every name and type in a zone file and compares the answers. It
ignores TTLs, SOA, NS, DNSSEC types and external-dns' ownership TXT records. It exits 1 on any other
difference and when a lookup gets no answer. `--expect NAME/TYPE` names a difference that is meant to be there.

It finds what is missing or changed at the nameserver, not records that exist only there: for those, export the zone from the new
provider and compare that file with the old one's nameserver. Cloudflare adds CAA issuers of its own to its answers, so CAA
differs from its export.

Port 53 is intercepted at home, except on VLAN 20, so run `dig` on the NAS or a VPS:

```
./compare_zone.py cadshosting.com.zone ns1.desec.io ns2.desec.org --expect _dmarc.cadshosting.com/TXT --dig "ssh <options> resolver-01.vps.greyrock.io dig"
```

## deSEC tokens

`desec_tokens.py ZONE` makes the deSEC tokens that write to a zone, limits each to its own records and stores them: the cluster's and Home Assistant's in 1Password, dns-01's and dns-02's in OpenBao. Those of `nas`, `resolver-01` and
`resolver-02` land in OpenBao too, where these hosts do not read them: copy a new one into the host's sops file, as nix-config's
[NAS page](https://github.com/greyrock-labs/nix-config/blob/main/docs/servers/nas.md#credentials) shows. The
owner runs it with a deSEC token that can manage tokens. The list of tokens, paths and rules is at the top of the script; a second run
only adds what is missing.

## Unleashed client names

`unleashed_rename.py` sets Unleashed's client names from the reservations CSV (name and MAC
per row), with an optional second CSV (`name,mac`) as a fallback for clients without a reservation. It
logs in once and stops on a failed login, so it cannot lock the account. Without `--apply` it
only lists the changes.

```
UL_USER=$(kubectl -n network get secret wifi-cert-updater-ruckus -o jsonpath='{.data.UPDATER_USERNAME}' | base64 -d) \
UL_PASS=$(kubectl -n network get secret wifi-cert-updater-ruckus -o jsonpath='{.data.RUCKUS_PASSWORD}' | base64 -d) \
python3 unleashed_rename.py <reservations.csv> [--fallback <clients.csv>] [--apply]
```


## Unleashed airtime

`unleashed_airtime.sh` prints every AP's channel and channel use (total, busy, own tx and rx)
for one radio, reading each AP's own CLI in parallel; the master is read through `ap-mode`.
It is read-only and needs `expect` plus the Unleashed login in `UL_USER` / `UL_PASS`
(the admin login in the owner's 1Password item "Ruckus Unleashed"; agents have no access). See
[wifi-baseline.md](../wifi-baseline.md) for what the numbers mean
on 2.4 GHz.

```
UL_USER=... UL_PASS=... ./unleashed_airtime.sh [wifi0|wifi1|wifi2]
```
