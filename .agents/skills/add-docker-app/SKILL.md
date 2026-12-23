---
name: add-docker-app
description: Use when deploying or changing an application on the docker hosts (nas) — docker-compose stacks under docker/, doco-cd deployments, "deploy X to the NAS", secrets or reverse-proxy wiring for a compose app
---

# Add an App to a Docker Host

Apps live in `docker/<host>/NN-<app>/docker-compose.yaml`, deployed GitOps-style by [doco-cd](https://github.com/kimdre/doco-cd) (config: `docker/<host>/.doco-cd.yaml`): it polls this repo's `main` every 5 minutes, auto-discovers stacks one directory deep, and **`delete: true` means removing (or renaming) a directory deletes the running stack**. Mirror an existing app rather than inventing structure:

| Host                   | Proxy                                                                                                                         | Network                                       | Reference apps                                                                    |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------------- |
| `nas` (TrueNAS) | traefik (`02-traefik`, docker provider with `exposedByDefault: false` plus an inline file provider, wildcard `*.greyrock.io`) | `apps`, or `network_mode: host`               | `06-zot` (labels, config, bind-mount storage), `03-exporters` (host network)      |

public-edge, fluxer, the resolvers, dns-01/02 and tailscale-exit-01 run NixOS ([nix-config](https://git.greyrock.io/greyrock-labs/nix-config)), not doco-cd: a name public-edge serves itself is `localHosts` in nix-config `nixos/modules/public-edge.nix`.

## Steps

1. **Directory**: next free `NN-` prefix on that host (`ls docker/<host>/`). The number is just ordering; keep it stable — renaming triggers delete+recreate.

2. **Compose file** — conventions from existing apps:
   - Top-level `name: <app>` and `container_name: <app>`, `restart: unless-stopped`.
   - Registry-qualified image with a pinned version tag. **Never write a tag from memory** — look up the upstream project's current release first. Plain tags are fine; Renovate manages digests/updates. Keep a `# renovate: datasource=docker depName=...` hint comment only if copying from an app that has one (e.g. `01-crowdsec`).
   - Set `user:` where the image supports it.
   - Config files: `config/` subdirectory, wired via a `configs:` block (`04-gatus`, `06-zot`) or a read-only bind volume.
   - Persistent data: on nas, named volume with `driver_opts` bind to `/mnt/tank/apps/<app>/<vol>` (see zot).

3. **Secrets**: add `VAR_NAME: kv:kv:hosts/<host>/<item>:<key>` under `external_secrets` in `docker/<host>/.doco-cd.yaml`, reference as `${VAR_NAME}` in the compose file. Every host with secrets reads them from OpenBao (`scripts/openbao/README.md`); use the path and key the value really has (ask the user; never guess) — doco-cd injects these as env vars at deploy time. The owner writes the value to that path first, then run `scripts/openbao/host_policies.py` and commit the policy it changes (`docker/<host>/README.md`, "doco-cd and OpenBao"). A host with no `external_secrets` has no secret provider; adding its first secret needs the OpenBao Agent and AppRole set up as on the others.

4. **Expose it** (only if it serves HTTP):
   - **nas**: join the `apps` network and add labels like `06-zot`: `traefik.enable`, a `Host()` router rule, the service port, and `dexd.enabled: 'true'` so dexd creates the DNS record pointing at traefik. To expose a service that runs on the host rather than in a container (such as the TrueNAS S3 service behind `s3.greyrock.io`), add a file-provider service to `02-traefik` and put the router labels on the traefik container itself.
   - Only publish `ports:` directly for non-HTTP protocols.

5. **Verify**: `docker compose -f docker/<host>/NN-<app>/docker-compose.yaml config --quiet` (unset `${VAR}` warnings are expected). Show the user the files before committing. Commit style: `feat(<app>): Deploy to NAS`.

## Common mistakes

- **Inventing an image tag** — check the upstream release; a hallucinated tag deploys nothing or the wrong thing.
- **Secret in compose but not in `.doco-cd.yaml`** — the `${VAR}` silently resolves empty.
- **Renaming/renumbering an existing app directory casually** — `delete: true` tears the old stack down, losing anonymous volumes.
