---
name: add-docker-app
description: Use when deploying or changing an application on the docker hosts (nas, public-edge) — docker-compose stacks under docker/, doco-cd deployments, "deploy X to the NAS", secrets or reverse-proxy wiring for a compose app
---

# Add an App to a Docker Host

Apps live in `docker/<host>/NN-<app>/docker-compose.yaml`, deployed GitOps-style by [doco-cd](https://github.com/kimdre/doco-cd) (config: `docker/<host>/.doco-cd.yaml`): it polls this repo's `main` every 5 minutes, auto-discovers stacks one directory deep, and **`delete: true` means removing (or renaming) a directory deletes the running stack**. Mirror an existing app rather than inventing structure:

| Host                   | Proxy                                                                                                                         | Network                                       | Reference apps                                                                    |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------------- |
| `nas` (TrueNAS) | traefik (`02-traefik`, docker provider with `exposedByDefault: false` plus an inline file provider, wildcard `*.greyrock.io`) | `apps`, or `network_mode: host`               | `06-zot` (labels, config, bind-mount storage), `03-exporters` (host network)      |
| `public-edge` (VPS)      | caddy-l4 (`03-caddy-l4`, Caddyfile)                                                                                           | external `edge` (no published ports for HTTP) | `04-gatus` (config file, secrets), `03-caddy-l4` (published ports)                |

## Steps

1. **Directory**: next free `NN-` prefix on that host (`ls docker/<host>/`). The number is just ordering; keep it stable — renaming triggers delete+recreate.

2. **Compose file** — conventions from existing apps:
   - Top-level `name: <app>` and `container_name: <app>`, `restart: unless-stopped`.
   - Registry-qualified image with a pinned version tag. **Never write a tag from memory** — look up the upstream project's current release first. Plain tags are fine; Renovate manages digests/updates. Keep a `# renovate: datasource=docker depName=...` hint comment only if copying from an app that has one (e.g. `01-crowdsec`).
   - Set `user:` where the image supports it.
   - Config files: `config/` subdirectory, wired via a `configs:` block (`04-gatus`, `06-zot`) or a read-only bind volume.
   - Persistent data: on nas, named volume with `driver_opts` bind to `/mnt/tank/apps/<app>/<vol>` (see zot); on public-edge, a named volume (see crowdsec, gatus).

3. **Secrets**: add `VAR_NAME: kv:kv:hosts/<host>/<item>:<key>` under `external_secrets` in `docker/<host>/.doco-cd.yaml`, reference as `${VAR_NAME}` in the compose file. Every host with secrets reads them from OpenBao (`scripts/openbao/README.md`); use the path and key the value really has (ask the user; never guess) — doco-cd injects these as env vars at deploy time. The owner writes the value to that path first, then run `scripts/openbao/host_policies.py` and commit the policy it changes (`docker/<host>/README.md`, dns-02's in `docker/dns-01/README.md`, "doco-cd and OpenBao"). A host with no `external_secrets` (scrypted-worker, tailscale-exit-01) has no secret provider; adding its first secret needs the OpenBao Agent and AppRole set up as on the others.

4. **Expose it** (only if it serves HTTP):
   - **public-edge**: join the `edge` network (`networks: default: {name: edge, external: true}`), publish no HTTP ports, then register `public-edge-<app>.greyrock.io` in **two places**: `VPS_LOCAL_HOSTS` in `03-caddy-l4/docker-compose.yaml` AND a `reverse_proxy <container>:<port>` site block in `03-caddy-l4/config/Caddyfile`.
   - **nas**: join the `apps` network and add labels like `06-zot`: `traefik.enable`, a `Host()` router rule, the service port, and `dexd.enabled: 'true'` so dexd creates the DNS record pointing at traefik. To expose a service that runs on the host rather than in a container (such as the TrueNAS S3 service behind `s3.greyrock.io`), add a file-provider service to `02-traefik` and put the router labels on the traefik container itself.
   - Only publish `ports:` directly for non-HTTP protocols. On public-edge, caddy-l4 already holds 22, 80 and 443 (see `docs/network/public-edge.md`).

5. **Verify**: `docker compose -f docker/<host>/NN-<app>/docker-compose.yaml config --quiet` (unset `${VAR}` warnings are expected). Show the user the files before committing. Commit style: `feat(<app>): Deploy to NAS`.

## Common mistakes

- **Inventing an image tag** — check the upstream release; a hallucinated tag deploys nothing or the wrong thing.
- **Secret in compose but not in `.doco-cd.yaml`** — the `${VAR}` silently resolves empty.
- **Publishing HTTP ports on public-edge** — everything HTTP goes through caddy-l4 over `edge`; published ports bypass TLS and auth.
- **Registering the hostname in only one of Caddyfile / `VPS_LOCAL_HOSTS`** — both are required.
- **Renaming/renumbering an existing app directory casually** — `delete: true` tears the old stack down, losing anonymous volumes.
