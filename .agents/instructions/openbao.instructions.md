# OpenBao for agents

Read this before an agent reads, writes or deletes anything in the NAS OpenBao
(`https://bao.greyrock.io`). The layout, the policies and the owner's logins are in
`scripts/openbao/README.md`. The cluster's secrets are in 1Password (`onepassword.instructions.md`).

## Logging in

Agents log in with their own credential and policy `agent`, never with the owner's token.

- Claude Code, on the owner's workstation (`10.1.10.15`) or desktop (`10.1.10.20`): AppRole
  `claude-code`, whose `secret_id` and token are bound to those two addresses. Each machine
  keeps its `role_id` and `secret_id` in its keyring (Secret Service, `secret-tool`). Log in
  with the CLI directly, no wrapper, writing the token to a file on tmpfs:

  ```sh
  umask 077
  install -d -m 700 "$XDG_RUNTIME_DIR/bao-claude-code"
  secret-tool lookup service openbao account claude-code-secret-id |
    bao write -address=https://bao.greyrock.io -field=token auth/approle/login \
      role_id="$(secret-tool lookup service openbao account claude-code-role-id)" secret_id=- \
    > "$XDG_RUNTIME_DIR/bao-claude-code/token"
  ```

  Then pass the token on every call:

  ```sh
  BAO_TOKEN="$(cat "$XDG_RUNTIME_DIR/bao-claude-code/token")" \
    bao kv get -address=https://bao.greyrock.io -field=<key> kv/<path>
  ```

  The token lasts 1h, renewable to 12h; log in again when a call answers `permission denied`
  because the token expired (`bao token lookup` with the same `BAO_TOKEN` shows its `ttl`).
  Never run `bao login`, and never call `bao` without `BAO_TOKEN`: both use
  `~/.vault-token`, which holds the owner's login. Using the owner's token needs his go for
  that task, its `ttl` checked first.

  Claude Code's own GitHub account is `greyrock-agent-smith` (team `Agents`, write on every
  repository). Its token is in `kv/workstation/github-agent-smith` (`token`), issued as
  `claude-code-local` and valid until 2027-12-28; only the wrappers `tgit` and `tgh` use it.

  Cloud sessions use a separate GitHub CLI login of the same account, without expiry. It is stored in
  the owner's Claude account, sent there by `/web-setup`, and revoked on GitHub in the agent's account
  under Settings > Applications > Authorized OAuth Apps, entry GitHub CLI.

  Its login key for the hosts is `ssh_private_key` in `kv/workstation/forgejo-tank`, the
  only key there. The path keeps the name of the agent's old Forgejo account.
  Home Assistant's SSH add-on accepts it too, for the user `hassio`.

## What the agent policy allows

All of `kv/` except `kv/admin/`: read, write (a new version), soft-delete (`bao kv delete`,
the data stays) and undelete (`bao kv undelete`), read and list metadata, and write a path's
`custom_metadata` (not under `kv/cluster-push/`). Refused: anything under `kv/admin/`,
`bao kv destroy`, `bao kv metadata delete` and every other metadata change (`max_versions`,
`delete_version_after`). Do not look for ways around a refusal; report it.

`custom_metadata` records where a secret came from (`issuer`, `name`, `used_by`). Write it when
you store a new secret, never with a value or anything derived from one:
`bao kv metadata patch -custom-metadata=<field>=<text> kv/<path>` changes only the fields it
names, while `bao kv metadata put` replaces them all. When a path holds several credentials, put the
key in front of each field (`<key>_issuer`, `<key>_name`, `<key>_used_by`), so one record does not
overwrite another.

## When an agent may write or delete

- Read freely what the task needs, by field (`-field=<key>`); never print a value, write it to
  a file in a repository, or dump a whole secret. Compare values by hash.
- Write only when the owner asked for that change, or the task's approved plan names the path
  and key. State the path and key before writing; the value comes from stdin or a file on
  tmpfs, never the command line.
- Soft-delete only what the agent itself wrote by mistake in the same task, what the owner
  named, or a secret the task left with no reader (next item). A write to an existing path is a new version, so a wrong write is undone by rolling
  back (`bao kv rollback -version=<n>`), not by deleting.
- No stale secrets (owner's standing rule): when a change removes or replaces the last reader of a
  path (a stack, app, ExternalSecret, host or `nixos_hosts.yaml` entry), the same task cleans it
  up without being asked. Grep the repository (and nix-config) to confirm nothing else reads it;
  revoke the credential where it was issued first (a Cloudflare token in the Cloudflare dashboard,
  by the owner; a Technitium API token through `/api/admin/sessions/delete`, since a session cannot
  delete itself); soft-delete the path, and check that the services that used to read it, and everything
  else, stay healthy with it gone; say what was removed in the PR or the final report. Never
  leave it as a leftover to mention. When only one key of a path lost its last reader, revoke that
  credential and write a new version of the path without the key and its metadata fields, all other
  keys unchanged (compare by hash); the path stays. No hard delete by hand: the CronJob
  `security/openbao-kv-purge` deletes the path's metadata 30 days after the soft delete
  (`scripts/openbao/README.md`, "Purge after 30 days").
- Write nothing new to `kv/cluster/` or `kv/cluster-push/`: the cluster's secrets are in 1Password. The exception is the five values
  that hosts read too, which change in both places (`docs/platform.md`, "Secrets").

## What to report after each write or delete

- The path and the key (never the value).
- The version written or deleted, from the command's output (`version` in `bao kv put` and
  `bao kv metadata get`).
- How to undo it: `bao kv rollback -version=<previous> kv/<path>` for a write over an earlier
  version, `bao kv delete -versions=<n> kv/<path>` for a new path, `bao kv undelete
  -versions=<n> kv/<path>` for a soft-delete.

The audit log on the NAS records every request with the agent's policy
(`scripts/openbao/README.md`); it is how the owner checks what an agent did.
