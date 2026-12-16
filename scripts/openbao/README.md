# OpenBao tooling

Scripts for the move from 1Password to OpenBao (`docs/plan.md`). The unlocker runs on dns-01
([docker/dns-01/README.md](../../docker/dns-01/README.md#openbao-unlocker)), the main OpenBao on
the NAS ([docker/nas/README.md](../../docker/nas/README.md#openbao)).

| Script | Runs on | Does |
| --- | --- | --- |
| `unlocker-keys.sh` | the owner's workstation | makes the unseal CA, the unlocker's certificate and its static seal key |
| `unlocker-init.sh` | the unlocker's host, as root | initialises the unlocker, creates `nas-unseal`, its backup, the seal policy and token |
| `unlocker-restore-check.sh` | the owner's workstation (podman) | proves a `nas-unseal` backup decrypts what the unlocker encrypted |
| `nas-init.sh` | the NAS, as root | initialises the NAS OpenBao and creates the snapshot job's token |

None of them prints key material. Everything they make that is secret goes only into the
`OpenBao` vault in the owner's 1Password, which no service account can read, never into the
repository or a log.

## Break-glass items

Documents in the `OpenBao` vault:

| Item | File | What |
| --- | --- | --- |
| `Unseal CA - key` | `unseal-ca.key` | the CA's private key, never on a host |
| `Unseal CA - certificate` | `unseal-ca.crt` | the CA the NAS OpenBao pins (`tls_ca_cert`) |
| `Unlocker dns-01 - static key` | `static.key` | the unlocker's static seal key; the dns playbook installs it |
| `Unlocker dns-01 - TLS certificate` | `tls.crt` | the unlocker's certificate; the dns playbook installs it |
| `Unlocker dns-01 - TLS key` | `tls.key` | its private key; the dns playbook installs it |
| `Unlocker dns-01 - init` | `init.json` | the unlocker's recovery key and root token |
| `Unlocker dns-01 - nas-unseal backup` | `nas-unseal.backup` | the transit backup that rebuilds a lost unlocker |
| `Unlocker dns-01 - seal token` | `seal-token.json` | the NAS seal's token; the nas playbook installs it |
| `NAS OpenBao - init` | `init.json` | the NAS OpenBao's recovery key and first root token |

## Making the CA, certificate and static key

Once, on the workstation, in a directory on a tmpfs that only you can read:

```sh
repo=~/src/greyrock-labs/home-ops
dir=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/dev/shm}")
cd "$dir"
"$repo/scripts/openbao/unlocker-keys.sh" ca
"$repo/scripts/openbao/unlocker-keys.sh" cert dns-01 10.1.20.23
"$repo/scripts/openbao/unlocker-keys.sh" static-key dns-01
```

The CA is valid 20 years, the certificate 10, with `dns-01.internal.greyrock.io` and
`10.1.20.23` as SANs (the seal connects by address). The static key is 32 random bytes as 64
hex characters without a trailing newline: OpenBao refuses the file with one. Store the five
files as the documents above (`op document create <file> --vault OpenBao --title <item>`),
then delete the directory.

## Re-issuing the unlocker's certificate

Prometheus warns 90 days before it expires. A new certificate from the same CA leaves the NAS
seal config unchanged. Restore the CA into a temporary directory, sign, store, install:

```sh
umask 077
repo=~/src/greyrock-labs/home-ops
dir=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/dev/shm}")
cd "$dir"
op document get 'Unseal CA - key' --vault OpenBao --out-file unseal-ca.key
op document get 'Unseal CA - certificate' --vault OpenBao --out-file unseal-ca.crt
host=dns-01 addr=10.1.20.23
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
  -keyout "$host-unseal.key" -subj "/CN=$host.internal.greyrock.io" \
  -addext "subjectAltName=DNS:$host.internal.greyrock.io,IP:$addr" |
  openssl x509 -req -CA unseal-ca.crt -CAkey unseal-ca.key -CAcreateserial \
    -days 3650 -copy_extensions copy -out "$host-unseal.crt"
chmod 600 "$host-unseal.key"
op document edit "Unlocker $host - TLS certificate" "$host-unseal.crt" --vault OpenBao
op document edit "Unlocker $host - TLS key" "$host-unseal.key" --vault OpenBao
cd "$repo" && rm -rf "$dir"
ansible-playbook -i ansible/dns/inventory.yaml ansible/dns/playbook.yaml -l "$host" --tags openbao-unseal
```

`unlocker-keys.sh cert` runs the same `openssl` pipeline. The playbook installs the new files
and restarts the unlocker, which reads them only at start.

## Initialising the unlocker

Once the stack runs (sealed, not initialised):

```sh
ssh dns-01.internal.greyrock.io sudo bash -s < scripts/openbao/unlocker-init.sh
```

It initialises with one recovery key, enables `transit`, creates `nas-unseal` with
`exportable=true` and `allow_plaintext_backup=true` (a key backs up only with both), takes its
backup, writes the `nas-unseal` policy (`transit/encrypt/nas-unseal`,
`transit/decrypt/nas-unseal`, `auth/token/renew-self`) and creates the seal token: orphan,
periodic at `768h` (the token mount's default maximum), only that policy. It prints the
SHA-256 of each secret file. The files are in `/run/openbao-unseal-init` on the host (tmpfs,
root only, gone at reboot): copy them into the vault straight from the host, compare the
hashes, then remove the directory.

The seal token lapses if nothing renews it for 768 hours: the NAS OpenBao renews it once it
uses it (stage 3).

## Restore check

Proves the `nas-unseal` backup rebuilds the key, in a throwaway dev server with no network:

```sh
op document get 'Unlocker dns-01 - nas-unseal backup' --vault OpenBao |
  scripts/openbao/unlocker-restore-check.sh "<ciphertext>"
```

`<ciphertext>` is one the unlocker made of `unlocker restore check` (`unlocker-init.sh` writes
it to `check.ciphertext`; it is not secret). For a later drill, make a new one in a shell on
dns-01: paste the root token from `Unlocker dns-01 - init` at the silent prompt (exported, so
`sudo` can pass it on), then encrypt:

```sh
read -rs BAO_TOKEN && export BAO_TOKEN
sudo --preserve-env=BAO_TOKEN docker exec -e BAO_ADDR=https://10.1.20.23:8200 \
  -e BAO_SKIP_VERIFY=true -e BAO_TOKEN openbao-unseal \
  bao write -field=ciphertext transit/encrypt/nas-unseal plaintext=dW5sb2NrZXIgcmVzdG9yZSBjaGVjaw==
unset BAO_TOKEN
```

It prints the ciphertext (`vault:v1:…`); pass it, quoted, as `<ciphertext>` above.

A rebuilt unlocker restores the backup the same way: `bao secrets enable transit`, then
`bao write transit/restore/nas-unseal backup=-` with the backup on stdin.

## Initialising the NAS OpenBao

Once the stack runs (sealed, not initialised) and the playbook has placed the seal files:

```sh
ssh nas.internal.greyrock.io sudo bash -s < scripts/openbao/nas-init.sh
```

It initialises with one recovery key; the seal then unseals OpenBao through the unlocker. The
audit device is set up again just after that first unseal, and until it is, OpenBao refuses
every request ("error fetching salt"), so the script waits for an audited request before going
on. A run that stopped after init carries on when it is run again, as long as `init.json` is
still in `/run/openbao-init`. It
writes the `openbao-snapshot` policy (`sys/storage/raft/snapshot` read, `auth/token/renew-self`)
and the snapshot job's token (orphan, periodic `768h`, only that policy) straight to
`/mnt/tank/apps/openbao/backup/snapshot-token`, where it stays. `init.json` goes to
`/run/openbao-init` (tmpfs, root only, gone at reboot) and the script prints its SHA-256. Copy it
into the vault straight from the NAS, compare the hashes, then remove the directory:

```sh
ssh nas.internal.greyrock.io sudo cat /run/openbao-init/init.json | op document create - --vault OpenBao --title 'NAS OpenBao - init' --file-name init.json >/dev/null
op document get 'NAS OpenBao - init' --vault OpenBao | sha256sum
ssh nas.internal.greyrock.io sudo rm -rf /run/openbao-init
```

The root token sets up the owner's logins (OIDC through Kanidm, a userpass fallback) and is
then revoked; a new one comes from the recovery key (`bao operator generate-root`).

If the snapshot token lapses (the NAS OpenBao or the job stopped for more than 768 hours),
`OpenBaoSnapshotMissing` fires; make a new one with the same `bao token create` line in
`nas-init.sh`, logged in as the owner, and write it to the same file.
