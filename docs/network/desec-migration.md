# Moving public DNS from Cloudflare to deSEC

> **For agentic workers:** use superpowers:executing-plans. Tick each step when it is verified and write the result under it.
> Steps marked **GO** change something live: state the exact change and wait for the owner.

**Goal:** serve `cadshosting.com` and `greyrock.io` from deSEC with DNSSEC, move everything that writes to them, then move
the five other zones.

**Approach:** one zone at a time, `cadshosting.com` first. It is the smaller zone, no Caddy host or Home Assistant depends on
it, and a new deSEC account can probably hold only one domain until that one is secured. The deSEC zone is filled and
compared while Cloudflare still serves the names. Nameservers change first, DS records are added days later.

## Rules for the whole move

- Every client gets its own deSEC token, OpenBao path and record. No sharing.
- Cloudflare's records are never deleted by us before the last stage.
- No DS record while any resolver may still use Cloudflare's nameservers: those answers would fail validation.
- Port 53 is intercepted at home. Check over HTTPS (`https://1.1.1.1/dns-query`; other DoH names fail here) or with `dig`
  on `resolver-01.vps.greyrock.io`.

## What was found (2026-12-29)

| Subject | Finding | Consequence |
| --- | --- | --- |
| DNSSEC, our two zones | No DS at either registry; Cloudflare says `disabled`. The registry entries changed on 2026-12-29 at 04:11 and 04:35 UTC, which fits a DS removed then. Later that day `1.1.1.1`, `8.8.8.8` and `9.9.9.9`, asked from resolver-01, had no DS either, and the owner confirmed they are gone | No wait for a cached DS |
| DNSSEC, the other five | They had a DS from Cloudflare. Later on 2026-12-29 neither `1.1.1.1` nor Porkbun showed one | Check again before their nameservers change: a DS still there would take the domain down |
| Delegation TTL | Registry NS: `.com` 48 h, `.io` 1 h. Cloudflare's own NS records: 24 h | Wait before adding a DS: 48 h for `cadshosting.com`, 24 h for `greyrock.io` |
| deSEC domain limit | In its source, limit = secured domains + 1 for a new account. The account page shows the real `limit_domains` | Zones move one after another |
| deSEC TTL | Minimum 900 s by default (3600 s in Caddy's plugin), against 300 s now; negative answers 300 s | Changes take up to 15 minutes to be seen |
| deSEC API limits | Per domain 15 writes/min, 100/h, 300/day; per account 2000 requests/day | Import in bulk. external-dns refreshes every 10 minutes, a few hundred requests a day |
| Token policies | Writes can be limited by domain, name and type. Reads cannot: every token reads every zone in the account | Challenge tokens can write one TXT name only |
| Cloudflare after the move | A Free zone is deleted 7 days after Cloudflare marks it "moved", still answers until purged 7 days later, and gets **new** nameservers if added again | The easy way back lasts about 7 days per zone. The zone goes away without us |
| Shared challenge name | cert-manager and five Caddy hosts all write `_acme-challenge.greyrock.io`. deSEC clients read, change and write the whole record set, so two at the same moment can overwrite each other | Run forced renewals one at a time. Normal ones retry |
| Bootstrap order | The webhook chart needs cert-manager's CRDs and a certificate from cert-manager before its pod starts, and our helmfile uses `wait: true` | On a new cluster, webhook before cert-manager would hang. Our helmfile keeps cert-manager first (see below) |
| Certificates | Gateways expire 2027-01-04, next renewal 2027-01-02 about 11:50 Eastern. `internal-greyrock-io` renews 2027-02-07. The Caddy hosts expire 2027-03-22 to 03-24. Home Assistant expires 2027-02-02 and renews from 2027-01-03 | Only the gateway certificates are urgent |
| Home Assistant | Let's Encrypt app 6.5.0 supports `dns-desec` and has `dry_run` and `force_renew` | Supported, and can be proven without waiting |
| Router | `docs/router-cert-updater-mikrotik/design.md` says the acme.sh container is gone; `docs/network/tools/gen_office_gw.py` still lists it and its `CF_Token` | Check the router in cleanup, and fix the generator |

### Records no repository holds

- **`cadshosting.com` (12 records):** CAA ×2, MX ×2, SPF, `_dmarc`, `em1463844`, `link`, `s1463844._domainkey` (SMTP2GO),
  `fm1`–`fm3._domainkey` (Fastmail).
- **`greyrock.io`:** the same set, plus `mail` (A), `home` and `_acme-challenge.home` (Nabu Casa) and ten SRV records.
- `plex.greyrock.io` and `status.greyrock.io` come from HTTPRoutes, but have no ownership record in Cloudflare, so external-dns
  never managed them. In deSEC it creates and owns them.

## Decisions

| Subject | Choice | Reason |
| --- | --- | --- |
| external-dns policy | **`sync`** at deSEC | It deletes only records carrying our ownership TXT, so mail and CAA are safe. `upsert-only` would leave names of removed apps pointing at the VPS. The one risk, DNSEndpoints pruned during the move, is closed in stages 1 and 4 |
| Old external-dns during the move | `sync` → **`upsert-only`** | New names still reach Cloudflare, so the way back stays complete, and nothing can be deleted there |
| Broken SRV targets | Corrected (owner, 2026-12-29) | `_autodiscover`, `_caldavs`, `_carddavs`, `_imaps`, `_pop3s` lose the extra `.greyrock.io` |
| DMARC reports | To dmarcian, for all seven zones (owner, 2026-12-29) | Cloudflare's report address belongs to its own service. Policy stays `p=reject` |
| Other zones | All five, afterwards (owner, 2026-12-29) | Stage 7 |

**What does not change:** issuer `gts` with its account key, EAB and `enableDurationFeature`; external-dns' two domain filters,
`enableGatewayListenerSets` and `labelFilter`; the three DNSEndpoints; and Caddy's `acmeCA`, `acme_eab` and `key_type`. In the
bootstrap helmfile cert-manager stays ahead of the webhook, while in Flux cert-manager depends on the webhook, so that the
issuer never points at a solver that is not there.

## Tokens

Each token has a default policy without write permission, then only what is listed.

| Name at deSEC | OpenBao path, key `token` | May write |
| --- | --- | --- |
| `cert-manager` | `kv/cluster/desec-cert-manager` | TXT `_acme-challenge` in both zones, TXT `_acme-challenge.internal` in `greyrock.io` |
| `external-dns` | `kv/cluster/desec-external-dns` | A, AAAA, CNAME and TXT in both zones, except TXT at the zone's own name and at `_dmarc` |
| `caddy - <host>`: nas, dns-01, dns-02, resolver-01, resolver-02 | `kv/hosts/<host>/desec-caddy` | TXT `_acme-challenge` in `greyrock.io`. The two resolvers also only from their own address (`192.210.150.84/32`, `64.188.8.13/32`) |
| `home-assistant` | `kv/hosts/home-assistant/desec-letsencrypt` | TXT `_acme-challenge.internal` in `greyrock.io` |
| `migration` (temporary) | `kv/workstation/desec-migration` | Create domains and write records; no token management; `max_age` 30 days. Revoked at the end of stage 7 |
| `desec-migration` (temporary), at Porkbun: API Access | `kv/workstation/porkbun-desec-migration`, keys `api_key` and `secret_api_key` | Nameservers and DS records of the domains being moved. Revoked at the end of stage 7 |

The owner makes `migration` on deSEC's web page, and the others with `docs/network/tools/desec_tokens.py`, once per zone. It asks for a short-lived management token without showing it, creates
tokens and policies through the API, stores each value straight into OpenBao and sets `issuer`, `name` and `used_by`. I check
by hash that all values differ. A policy needs its domain to exist, so `greyrock.io` policies follow in stage 4.

## Stage 0: Prepare (nothing live)

- [x] Owner: create the deSEC account and read its domain limit: 1 (2026-12-29). `greyrock.io` can be added once `cadshosting.com` is
      secured with DNSSEC.
- [x] Owner: add all seven domains in dmarcian. The report address for all of them is `3iucjkde@ag.us.dmarcian.com` (2026-12-29), and
      dmarcian publishes the record that allows reports from each domain.
- [x] Commit a comparison tool, `docs/network/tools/compare_zone.py`: arguments are a zone file and one or more nameservers. It asks each
      for every name and type in the file, ignores TTL, SOA, NS and the `k8s.main.*` and `externaldns-*` TXT records, and exits 1
      on a difference that is not on its `--expect` list.
- [x] Run it with Cloudflare against its own export: exit 0. The one difference is CAA, expected: Cloudflare adds issuers of its own to
      its answers. A changed MX, a missing name and a server that does not have the zone each gave exit 1.
- [x] Build home-ops branch A (stage 1, `feat/desec-cadshosting`) and nix-config branch C (stage 5, `feat/caddy-desec`), docs
      included, and test both. A: `flate test all` 320 passed, 2 skipped; `flate diff all` shows only the planned changes; the API server accepts the
      issuer in a dry run; the bootstrap helmfile lists the webhook. C: `nix flake check`, `lint` and `dns-records` pass, the NAS
      VM test passes, and resolver-02's Caddyfile is valid with `dns.providers.desec` v1.1.1.
- [x] In the render, the `externaldns-desec` Deployment has `webhook` as an init container with `restartPolicy: Always`.

## Stage 1: `cadshosting.com` filled at deSEC

**Home-ops PR A**

- Create `kubernetes/apps/cert-manager/cert-manager-webhook-desec/` (`ks.yaml`, `app/`), group `acme.greyrock.io`, secret
  `desec-issuer-token`.
- Move `clusterissuer.yaml` to `cert-manager/app/issuers/gts.yaml` with two solvers: deSEC with
  `selector.dnsZones: [cadshosting.com]`, Cloudflare for the rest. Same object and same Kustomization, so nothing is pruned.
- `cert-manager/ks.yaml`: `dependsOn` the webhook. Bootstrap helmfile: webhook after cert-manager, before external-secrets.
- Create `kubernetes/apps/network/external-dns/desec/` and its Kustomization `externaldns-desec`, both filters set to
  `cadshosting.com` only.
- `external-dns/cloudflare/`: policy `upsert-only`; annotation `kustomize.toolkit.fluxcd.io/prune: disabled` on all three
  DNSEndpoints.

Steps:

- [x] Owner: make the `migration` token on deSEC's Token Management page and store it (2026-12-29).
- [x] **GO** Create the zone at deSEC with it: hand-made records only, DMARC already pointing at dmarcian. Done 2026-12-29 with 12
      records. Its nameservers answered `REFUSED` for about 100 s, then served it. `ns1.desec.io` and `ns2.desec.org` match the import, 10
      of 10 record sets, and match Cloudflare's export except for `_dmarc`, as intended.
- [x] Owner: run `docs/network/tools/desec_tokens.py cadshosting.com` (`cert-manager`, `external-dns`). Their policies need the zone to
      exist. Done 2026-12-29: values differ, both can read, and both get 403 for MX, for `_dmarc` and for the token list.
- [x] Owner: make the Porkbun key `desec-migration` and store it (2026-12-29; it reads all seven domains). The agent then changes nameservers and DS records, each after a **GO**.
- [ ] **GO** Renew `network/cadshosting-com`, wait for Ready, then merge PR A.
- [ ] `externaldns-desec` creates `fluxer`, `ingress-ext`, `status` and `trusttracker`. The Cloudflare instance logs no deletions.
- [ ] Comparison tool against deSEC: the only difference is `_dmarc`.

## Stage 2: `cadshosting.com` switched

- [ ] **GO** At Porkbun: nameservers → the two deSEC lists for the zone
      (`ns1.desec.io`, `ns2.desec.org`). No DS yet.
- [ ] The `.com` servers and `1.1.1.1` give deSEC's nameservers.
- [ ] Test certificate `*.cadshosting.com` from `gts` into a throwaway Secret: Ready. Note how long it took, then delete it. Until 48 h
      have passed a failure can be a cached delegation: retry before looking further. The real certificate has about 4 days before
      it renews.
- [ ] Throwaway DNSEndpoint `desec-test.cadshosting.com`: created, changed and deleted, each seen at `ns1.desec.io`.
- [ ] Mail: MX, SPF, DKIM and DMARC match. SMTP2GO shows the domain verified. A Fluxer mail to an outside mailbox passes SPF or DKIM
      and DMARC.
- [ ] `status.cadshosting.com`, `trusttracker.cadshosting.com` and `fluxer.cadshosting.com` answer from outside.

**Way back:** put Cloudflare's nameservers (`aida`, `elmo`) back and revert PR A.

## Stage 3: `cadshosting.com` signed

- [ ] **GO** At least 48 h after the switch, at Porkbun: add the DS values deSEC shows for the zone.
- [ ] `delv` on resolver-01 says `fully validated`, and `1.1.1.1` answers with AD set.
- [ ] Ask deSEC to check the delegation: it shows `secure`, and `limit_domains` rises to 2.

**Way back from here on:** remove the DS, wait 24 h, then change the nameservers.

## Stage 4: `greyrock.io`

**Home-ops PR B**

- `external-dns/desec/`: add `greyrock.io` to both filters; move the three DNSEndpoints here, without the annotation.
- Delete `external-dns/cloudflare/` and its Kustomization, `externalsecret` `cert-manager-cloudflare`, and the Cloudflare solver.
  `gts` keeps one solver, deSEC, without a selector.
- Docs, below.

Why the move is safe: Flux deletes only objects that still carry the old Kustomization's labels and lack `prune: disabled`
(checked in kustomize-controller's source). Whichever side runs first, one of the two protects them.

Steps:

- [ ] **GO** Create the zone with its hand-made records, corrected SRV targets and the dmarcian address.
- [ ] Owner: run `desec_tokens.py greyrock.io` (new policies for the first two tokens, then five Caddy tokens and Home Assistant's).
- [ ] Confirm the annotation is live on all three DNSEndpoints.
- [ ] **GO** Renew `greyrock-io`, wait for Ready, then merge PR B.
- [ ] The three DNSEndpoints still have their original creation time. external-dns fills the zone.
- [ ] Comparison tool: only the five SRV records and `_dmarc` differ.
- [ ] **GO** At Porkbun: nameservers → deSEC, right after the comparison.
- [ ] Repeat stage 2's checks: test certificate for `*.greyrock.io`, test record, mail from `no-reply@greyrock.io`, and every
      `envoy-external` name from outside. Also `home.greyrock.io` (Nabu Casa) and `flux-webhook.greyrock.io` (a push reaches Flux).
- [ ] **GO** At least 24 h later: add the DS, then check as in stage 3.

**Way back before the DS:** restore the nameservers and revert PR B. Afterwards, remove the DS and wait 1 h first.

## Stage 5: Caddy hosts and Home Assistant

**nix-config PR C**

- `pkgs/caddy-cloudflare` → `pkgs/caddy-desec`, plugin `github.com/caddy-dns/desec`, comment
  `# renovate: datasource=github-tags depName=caddy-dns/desec`. The regex manager and CI hash step match by path and shape, so
  they need no change. Update `flake.nix`.
- `nixos/modules/internal-caddy.nix`: `acme_dns desec {$DESEC_TOKEN}` and `tls_resolvers 1.1.1.1 1.0.0.1` in the global options;
  `propagation_delay 5m` and `propagation_timeout 6m` in the site's `tls`; token from `kv/hosts/<host>/desec-caddy`.
- `nixos/tests/nas.nix` and `nas.py`: the replaced strings and the new path.

Steps, once `greyrock.io` is served by deSEC:

- [ ] Push the branch to `testing-resolver-02`, which changes that host only.
- [ ] Force a renewal there with a temporary `renewal_window_ratio`, so Caddy keeps serving the old certificate meanwhile. If that
      does not start one, move the certificate files aside instead: about 6 minutes without HTTPS on that host.
- [ ] The certificate served by `resolver-02.greyrock.io` has a new start date.
- [ ] **GO** Merge PR C. Every host switches and stays healthy.
- [ ] Force one renewal at a time: resolver-01, dns-02, dns-01, nas. The NAS is last because OpenBao is behind its Caddy, and only
      with the method that keeps serving.
- [ ] **GO** Home Assistant app: `provider: dns-desec`, the new token, `propagation_seconds: 300`, Cloudflare token removed.
- [ ] Run it with `dry_run: true`: success. Then `force_renew: true` once, set both back to off, restart Home Assistant, and check
      the new expiry date.

If Home Assistant renews through Cloudflare on 2027-01-03 before this stage, nothing is lost: these steps still prove deSEC.

## Stage 6: Clean up

- [ ] Owner: revoke the Cloudflare tokens for cert-manager, external-dns, the five Caddy hosts and Home Assistant. Three have no
      recorded name in OpenBao (cert-manager and external-dns are named in `docs/network/public-edge.md`; the resolvers' are not):
      confirm each by its last use.
- [ ] Soft-delete `kv/cluster/cloudflare-cert-manager`, `kv/cluster/cloudflare-external-dns` and the five
      `kv/hosts/<host>/cloudflare-caddy`. Everything stays healthy.
- [ ] Check the router for a leftover `CF_Token` by counting entries, never printing them. Remove it from `gen_office_gw.py`.
- [ ] Ask the owner, then remove both zones from Cloudflare if it has not already done so. R2 and other credentials stay.

## Stage 7: The other five zones

`doonga.net`, `doonga.org`, `doonga.info`, `undercovermail.org`, `bonksquad.com`, in that order. They hold only mail records and
neither repository uses them. For each:

- [ ] Create the zone at deSEC with all records and the dmarcian address; compare.
- [ ] Check that the registry has no DS for it. If it has one, **GO** remove it at Porkbun and wait 24 h more.
- [ ] **GO** Nameservers → deSEC. Wait 48 h, check mail, then **GO** add deSEC's DS.

`bonksquad.com` also has `cf-bounce` records of Cloudflare's email service. Copy them unless the owner confirms nothing sends
through it.

- [ ] Remove the zones from Cloudflare after asking. Revoke deSEC's `migration` token and Porkbun's `desec-migration` key, soft-delete both paths and delete the local exports.

## Docs that change

- **home-ops, in PR B:** `docs/overview.md`, `docs/platform.md`, `docs/network/public-edge.md`, `docs/network/dns-dhcp.md`,
  `docs/network/upstream-dns.md`, `docs/apps.md`, `docs/bmc-cert-updater-asrock/design.md` and `docs/runbooks.md` (the 30-minute
  negative-answer time). Mentions of Cloudflare as a resolver stay.
- **nix-config, in PR C:** `docs/dns-records.md`, `docs/dependencies.md`, and the current-state parts of `docs/servers/README.md` and
  `docs/servers/nas.md`. Their dated records of past work stay as they are.
- The token table above moves to `docs/platform.md` and the hosts' pages. This plan is deleted once stage 7 is done.

## Most likely to go wrong

1. A DS added too early, or for the wrong key: the domain fails on validating resolvers. Covered by the waits and by `delv`.
2. A certificate check sees "no such name" just before the record appears and waits out the negative answer. Stage 2 measures it.
3. A DNSEndpoint is pruned while `sync` is on: public names vanish for up to 15 minutes. Covered by the annotation check.
4. Two clients write the challenge at once. Covered by one renewal at a time.
5. Something still sends through Cloudflare for a zone that has left. Covered by the mail checks.
