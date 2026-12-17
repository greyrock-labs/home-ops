# Router Certificate Updater — MikroTik — Design

- **Date:** 2026-12-10
- **Scope:** Flux-managed CronJob that installs the `*.internal.greyrock.io` certificate on
  `office-gw` (RB5009, `office-gw.internal.greyrock.io`, 10.1.99.1) and binds it to `www-ssl`

## Goal

A trusted certificate on the router's `www-ssl`, which serves the REST API `external-dns`
uses, with no certificate tooling and no Cloudflare token on the router itself. It
replaced an acme.sh container on the router, which kept its own certificate for `greyrock.io`
and `*.internal.greyrock.io` and a Cloudflare API token in its environment.

## Non-goals

- No new Certificate or ClusterIssuer: reuse the shared `internal-greyrock-io-tls` secret
  in `network` (RSA 2048, from the `gts` issuer). `*.internal.greyrock.io` covers
  `office-gw.internal.greyrock.io`; the router does not need the `greyrock.io` apex the
  acme.sh certificate carried.
- No other RouterOS services. `api-ssl` is disabled; only `www-ssl` is bound.

## Architecture

`kubernetes/apps/network/router-cert-updater-mikrotik/`, mirroring `jetkvm-cert-updater`:
an app-template CronJob (`@daily`) running `docker.io/kroniak/ssh-client`, with the script
and a pinned `known_hosts` in a ConfigMap.

- **SSH identity:** OpenBao `kv/cluster/mikrotik-cert-updater` (ed25519), through
  External Secrets. Its `private key` is stored as PKCS#8 (`BEGIN PRIVATE KEY`); the image's OpenSSH (built on OpenSSL 3)
  loads that form.
- **Router user:** `cert-updater`, group `cert-updater` (`ssh,ftp,read,write`; `ftp` is what
  allows SFTP), `address=10.1.20.0/24`, key-only (the router's `password-authentication` is
  `yes-if-no-key`). Pods reach the router masqueraded to their node's VLAN 20 address.
- **Host key:** the router's RSA host key, pinned in `app/config/known_hosts` under
  `office-gw.internal.greyrock.io`. The same key is pinned for netbox-inbound under the IP.
- **Egress:** `10.1.99.1/32` TCP 22 (SSH/SFTP) and 443 (the validation check). DNS comes
  from the cluster-wide `allow-dns-egress`.

## Script flow

1. Name the pair `cert-updater-<first 12 hex of sha256(tls.crt + tls.key)>`. RouterOS names
   the certificates of an imported PEM `<file-name>_0`, `_1`, ... in file order, and
   cert-manager writes the leaf first, so the leaf is `<name>.crt_0`.
2. If `www-ssl` is already bound to that leaf and `https://office-gw.internal.greyrock.io/`
   validates, exit.
3. Unless the leaf is already in the store with its private key (a re-run after a partial
   failure), upload `<name>.crt` and `<name>.key` with `scp` and `/certificate import` both.
4. Bind `www-ssl` to the leaf.
5. Remove the leaves earlier runs imported (`cert-updater-*.crt_0` under another hash) and
   leftover `cert-updater-*` files, then count to confirm: RouterOS reports a script error
   on stdout and `ssh` still exits 0. CA certificates are never removed. RouterOS skips
   importing a certificate that is already in the store, so the first run imported only
   the leaf; WR1 and GTS Root R1 were already there from acme.sh and are kept as `GTS WR1`
   and `GTS Root R1 (GlobalSign cross-sign)`. `www-ssl` serves the chain from the store.
6. Poll the HTTPS endpoint until it validates.

Certificates not named `cert-updater-*` are never touched.
