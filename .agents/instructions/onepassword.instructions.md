# 1Password for agents

Read this before an agent reads, writes or deletes anything in 1Password. The cluster's secrets are in the vault `Kubernetes`;
how they reach the apps is in `docs/platform.md`, "Secrets". The NixOS hosts' secrets are sops files in nix-config,
except dns-01's and dns-02's, which are in OpenBao (`openbao.instructions.md`).

## Logging in

Agents use their own service account, `claude-code`, never the owner's `op` login. It opens the vaults `Kubernetes` and `Agent` and no
other. Its token is in the keyring of the owner's workstation and desktop. Call `op` only through this function, in every example below too.
Without the token `op` would use the owner's login, so it stops when there is none:

```sh
aop() (
  OP_SERVICE_ACCOUNT_TOKEN="$(secret-tool lookup service onepassword account claude-code)"
  [ -n "$OP_SERVICE_ACCOUNT_TOKEN" ] || { echo "no service account token" >&2; exit 1; }
  export OP_SERVICE_ACCOUNT_TOKEN
  op "$@"
)
aop read "op://Kubernetes/<item>/<field>"
```

The account allows 1,000 requests a day and 100 writes an hour (`aop service-account ratelimit`), so read in batches and never in a loop that polls.
The cluster has its own way in, Connect, without that limit.

## Items

- One item per app or purpose, its name unique in the vault, each value a field of type password (`CONCEALED`) whose label is the `property` of the ExternalSecret.
  No label twice in an item: the store then refuses it.
- The notes record each credential: `issuer`, `name` (the exact label there) and `used_by`, one per line, with the field's name in front
  (`<field>_issuer`) when an item holds several. Never a value or anything derived from one.
- `recyclarr`, `bookorbit` and the two `agent-gateway-*` items are written by PushSecrets. Do not change them by hand.

## Reading, writing, deleting

- Never print a value or write it to a file in a repository. Compare values by hash. `op item create` and `op item edit` print the item: send
  their output to `/dev/null`.
- A value goes in through standard input, as the item's JSON, never on the command line. This replaces the field, adds it when there is none, and
  refuses an item that has the label twice:

  ```sh
  { aop item get <item> --vault Kubernetes --format json; <command that prints {"v":"<value>"}>; } |
    jq -es --arg f "<field>" '(.[1].v // error("no value")) as $v | .[0] | [.fields[] | select(.label == $f)] as $m
      | if ($m | length) > 1 then error("label is there twice")
        elif $m == [] then .fields += [{label: $f, type: "CONCEALED", value: $v}]
        else .fields |= map(if .label == $f then .value = $v else . end) end' |
    aop item edit <item> --vault Kubernetes --format json - >/dev/null
  ```

- Write only what the owner asked for or the task's approved plan names. 1Password keeps an item's earlier versions.
- When a change leaves a credential without a reader, revoke it at its issuer. If other fields of the item still have readers, remove only the
  unused field and its lines in the notes. Archive the item (`aop item delete <item> --vault Kubernetes --archive`) only when no field has a reader.
  Check that everything else that reads it is healthy.
- An ExternalSecret reads a changed value within 12 hours, or at once after
  `kubectl -n <namespace> annotate externalsecret <name> force-sync=$(date +%s) --overwrite`.
