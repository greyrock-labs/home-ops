# Applications

Every application in the cluster, by namespace. Each lives in
`kubernetes/apps/<namespace>/<app>/`. "Gateway" says how it is reached: `internal` is
`envoy-internal` (LAN only), `public` is `envoy-external` (through the
[public edge](network/public-edge.md)). Hostnames are under `greyrock.io` unless shown.

Platform namespaces (`kube-system`, `flux-system`, `cert-manager`, `external-secrets`,
`database`, `miroir-system`, `system`, `security`, `auth`, `crowdsec`, `kguardian`) are
described in [Kubernetes platform](platform.md); `observability` in [Monitoring](monitoring/README.md).

Public routes outside the tables below: `crowdsec-lapi` (for `public-edge` and
`fluxer`), `flux-webhook` (GitHub to Flux), `kromgo` (README badges), `gatus` and `status`
(the cluster status page), and `status.cadshosting.com` (gatus-cadshosting).

To add an application, follow the [add-app skill](../.agents/skills/add-app/SKILL.md).

## ai

Agents and the tools they use. Agent Gateway is the single entry point for models and MCP
servers.

| App                  | What it is                                                                                  | Hostname / gateway                   |
| -------------------- | ------------------------------------------------------------------------------------------- | ------------------------------------ |
| `agentgateway`       | Gateway for LLM providers and MCP servers; agents reach every model and tool through it     | `agentgateway`, internal             |
| `flux-mcp`           | MCP server for Flux and Kubernetes                                                          | none                                 |
| `kubectl-mcp`        | MCP server for kubectl                                                                      | none                                 |
| `kubesearch-mcp`     | MCP server for kubesearch (other home-ops repositories' HelmReleases)                      | none                                 |
| `home-assistant-mcp` | MCP server for Home Assistant                                                               | none                                 |
| `netbox-mcp`         | MCP server for NetBox                                                                       | none                                 |

## dev

| App              | What it is                                                         | Hostname / gateway  |
| ---------------- | ------------------------------------------------------------------ | ------------------- |
| `niks3`          | Nix binary cache for the NixOS hosts; CloudNativePG, S3 bucket     | `niks3`, internal   |

`niks3` is the Nix binary cache (`nix-config` CI pushes the desktop system's build outputs; the NixOS hosts
read from it). Objects live in the `niks3-cache` bucket of RustFS on `nas` (`s3.greyrock.io`, [RustFS](nas/README.md#rustfs)) with their own credentials
(`op://Kubernetes/rustfs-s3-niks3`); the bucket is private, so reads go through niks3's read proxy at
`https://niks3.greyrock.io`, which needs no client credentials. Narinfos are signed with the key at
`op://Kubernetes/niks3-signing-key` (public key `nix-cache-1:m/5YtOVRteRxabEaud00zjL6Te1XC3NoQI1Gl0Ke1iI=`); pushing
the server's own API token is at `op://Kubernetes/niks3-api-token`. CI jobs in `greyrock-labs/nix-config` push with a
short-lived GitHub Actions OIDC token (issuer
`https://token.actions.githubusercontent.com`), with scope `write` only, so no stored credential is involved. Its CloudNativePG database tracks which objects belong to
which store path for garbage collection (daily at 03:00, objects older than 30 days; only a failed run's pod is kept). At its start niks3 also installs a lifecycle rule on the bucket that aborts
incomplete NAR uploads after 2 days, for uploads its database no longer knows; its key owns the bucket for that. If S3 refuses the key, niks3 exits
at its start. The first deployment needs
the database seeded once (`just k8s seed-cnpg dev niks3`) before the Kustomization is merged.

The GitHub Actions runner for `nix-config` is in `actions-runner-system`
([README](../kubernetes/apps/actions-runner-system/README.md)). Its jobs run on the CI worker node `k8s-02`
([platform](platform.md#node-and-operating-system)).

## downloads

| App          | What it is                                       | Hostname / gateway         |
| ------------ | ------------------------------------------------ | -------------------------- |
| `prowlarr`   | Indexer manager for the *arr apps                | `prowlarr`, internal       |
| `radarr`     | Movies                                           | `radarr`, internal         |
| `sonarr`     | TV shows                                         | `sonarr`, internal         |
| `recyclarr`  | Syncs quality profiles into Radarr and Sonarr    | none                       |
| `sabnzbd`    | Usenet downloader                                | `sabnzbd`, internal        |
| `shelfmark`  | Book search and download                         | `shelfmark`, internal      |

Media and downloads are on NFS from `nas`; these apps scale to zero while NFS is down
(zeroscaler).

## kritika-system

| App              | What it is                                                         | Hostname / gateway  |
| ---------------- | ------------------------------------------------------------------ | ------------------- |
| `kritika`        | AI code review for pull requests; review runners in gVisor         | `kritika`, public   |

Kritika signs in through Pocket ID (`kritika` client): `kritika-admins` get the admin role and
`kritika-users` the member role. It has no local account, so signing in needs Pocket ID; reviews do not.
It serves one connection, `github`, for the GitHub App `greyrock-kritika`, which sends its webhooks to `/hooks/github`. The site is public because GitHub must reach it; without a sign-in it
answers only the page itself and its version. The App belongs to the organization `greyrock-labs`, where its keys are revoked
(Settings, Developer settings, GitHub Apps). Its client ID, private key and webhook secret are in
`op://Kubernetes/github-kritika` (`client_id`, `private_key`, `webhook_secret`), read by Kritika alone.
A repository is reviewed only once it is enabled on the account's Repositories page in Kritika.
Reviews run on `sol` through the owner's ChatGPT plan, which Kritika signs in to itself and keeps in its database. Scores
run on Anthropic's Sonnet, with the API key named `kritika` at console.anthropic.com (API keys, where it is revoked), in
`op://Kubernetes/anthropic-kritika` (`api_key`), read by Kritika alone.
When a call fails, OpenRouter answers it with its own latest `sol` or Sonnet, so a lost sign-in costs money but
stops no review. OpenRouter also makes the embeddings. Its API key is named `kritika` at openrouter.ai (Settings, Keys,
where it is revoked) and is in `op://Kubernetes/openrouter-kritika` (`api_key`), read by Kritika alone. To sign in to
ChatGPT again, forward port 1455 of a Kritika pod and run `/kritika chatgpt login chatgpt` in that same pod.
The replicas share the review runners' tool downloads in the RustFS bucket `kritika-cache`
([RustFS](nas/README.md#rustfs)), which can be emptied at any time.
Its two Pocket ID groups are in the namespace `dev`.

Its review runners run on the CI worker node `k8s-02` ([platform](platform.md#node-and-operating-system)).

## media

| App                  | What it is                                                         | Hostname / gateway                   |
| -------------------- | ------------------------------------------------------------------ | ------------------------------------ |
| `plex`               | Media server; also on its own load balancer `10.1.25.63`           | `plex`, public                       |
| `silo`               | Media server; CloudNativePG, Valkey, Meilisearch, S3; Pocket ID | `silo`, public |
| `audiobookshelf`     | Audiobooks and podcasts                                            | `audiobookshelf`, internal           |
| `bookboss`           | E-book library with import folder and Hardcover metadata           | `bookboss`, internal                 |
| `bookorbit`          | E-book library with import dock; CloudNativePG                     | `bookorbit`, internal                |
| `bindery`            | Book search and download into the BookOrbit library                | `bindery`, internal                  |
| `miru`               | Plex and Silo playback history and stats; CloudNativePG            | `miru`, internal                     |
| `motte`              | Deletes watched episodes, by Miru history                          | none                                 |
| `plex-image-cleanup` | Removes unused images from Plex's metadata                         | none                                 |

Silo is below 1.0: any minor release may break something, one comes out every Sunday, and none can go back to an older one, so
Renovate opens the update and the owner approves it after reading what changed upstream; the approval merges and deploys it. Going back means restoring the database
from before the update and the older image. Its Meilisearch stays on the version Silo pins, because Meilisearch does not open data
written by another version; Renovate leaves it alone, so compare the pin before approving: `MEILISEARCH_VERSION` in the Dockerfile of
`Silo-Server/silo-server` at the release's tag (the home-operations Dockerfile has no pin).
The image is home-operations' build of the official one, without its bundled PostgreSQL, Redis, Meilisearch and root init; it has the
same version numbers. It runs as `2000:2000` and keeps its state in `/config`. Media is mounted read-only.

Silo signs in through Pocket ID (`silo` client): members of `silo-users` may sign in, members of `silo-admins` are administrators.
The plugin that does this is set up in `resources/silo.yaml`. The first account created in the browser is the owner; it keeps its
password after it is linked to Pocket ID, so it also works while Pocket ID is down. Linking any other account turns its password off.
Libraries and everything else are set in Silo's admin pages and live in its database.

An account is in one Silo access group, which sets its libraries, quality, requests, downloads and limits; administrators are in none.
The Pocket ID groups `silo-family` and `silo-friends` are for the access groups Family and Friends, through the group mapping in
Silo's sign-in settings, where the first matching rule wins. They do not replace `silo-users`, which members also need to sign in.

Silo sends mail through SMTP2GO with its own SMTP user, as `no-reply@greyrock.io`. The mail settings come from the
HelmRelease, so they cannot be changed in the admin pages.

Silo cannot watch the media folders for changes, because they are on NFS, so real-time monitoring is off for each library. Sonarr
and Radarr report imports, renames and deletions instead, through one webhook source they share under Admin > Autoscan, whose main
switch must be on. Silo shows the webhook with its public address; both apps use
`http://silo.media.svc.cluster.local:8080/api/v2/autoscan/webhooks/<token>`. The source maps each root folder to Silo's path:
`/data/nas-media/media/tv` to `/data/nas-media/tv`, and `/data/nas-media/media/movies` to `/data/nas-media/movies`.

Silo sends approved requests to Sonarr at `http://sonarr.downloads.svc.cluster.local:8989` and to Radarr at
`http://radarr.downloads.svc.cluster.local:7878`. Both servers are added in Silo's admin pages with the app's own API key
(`op://Kubernetes/sonarr/api_key`, `op://Kubernetes/radarr/api_key`), which Silo keeps in its database; a changed key must be entered there too.

Artwork, preview images and downloaded subtitles are in the RustFS bucket `silo-assets`, avatars and other private files in
`silo-private`. Apps load artwork straight from `s3.greyrock.io` with presigned links. At home that name is the NAS; from the
internet it goes through `envoy-external`, where the route `silo-s3` passes only reads of these two buckets. The volume holds the
plugins. Silo's own backups are off, since CloudNativePG backs up the database. `SECRET_KEY` encrypts credentials in that
database: Silo does not start on a restored database without the same key.

| Name at the issuer | Issuer | Stored at | Used by |
| --- | --- | --- | --- |
| none (random values) | generated, not issued | `op://Kubernetes/silo/secret_key`, `meilisearch_master_key` | Silo; its Meilisearch |
| `silo` | RustFS on `nas` | `op://Kubernetes/rustfs-s3-silo/access_key_id`, `secret_access_key` | Silo, buckets `silo-assets` and `silo-private` |
| SMTP user `greyrock-silo` | SMTP2GO, Sending > SMTP Users | `op://Kubernetes/silo-smtp2go/password` | Silo, for sending mail |
| API key `miru-admin` (unscoped, full admin) | Silo, Admin > Sign-in & Security > API Keys | `op://Kubernetes/silo-miru/api_key` | Miru, also to approve requests |
| API key `Miru Realtime (<hash>)` (scope `admin:monitor:read`) | Silo; Miru creates it, revokes it on shutdown if it can, and removes leftovers before creating the next | nowhere, only in Miru's memory | Miru, for live updates |
| `Sonarr/Radarr Webhook` (token in the address) | Silo, Admin > Autoscan | the databases of Sonarr and Radarr, webhook connection | Sonarr and Radarr, shared by the owner's choice |
| OIDC client `silo` | Pocket ID (`PocketIDOIDCClient`) | cluster Secret `media/silo-oidc-credentials` | Silo |

To change Miru's Silo key, store the new one in its item, annotate the ExternalSecret (`kubectl -n media annotate externalsecret miru
force-sync=$(date +%s) --overwrite`; otherwise it takes up to 12 hours) and check that Reloader restarted Miru. A Git revert does not
change the key: to go back to read-only access, store a key with the scope `admin:monitor:read` the same way and delete `miru-admin`
in Silo.

## home-automation

Home Assistant itself runs outside the cluster; see the [Home Assistant docs](README.md#9-home-assistant).

| App        | What it is                                                                 | Hostname / gateway        |
| ---------- | -------------------------------------------------------------------------- | ------------------------- |
| `scrypted` | NVR for the cameras; detection on its worker pod on `k8s-03`. [README](../kubernetes/apps/home-automation/scrypted/README.md) | `scrypted`, internal; `nvr`, public |
| `bambuddy` | Bambu Lab 3D printer management                                            | `bambuddy`, internal      |

Both attach to a VLAN directly through Multus.

## selfhosted

| App            | What it is                                       | Hostname / gateway                          |
| -------------- | ------------------------------------------------ | ------------------------------------------- |
| `actual`       | Budgeting                                        | `actual`, internal                          |
| `atuin`        | Shell history sync                               | `atuin`, internal                           |
| `it-tools`     | Developer utilities                              | `it-tools`, internal                        |
| `karakeep`     | Bookmarks                                        | `karakeep`, internal                        |
| `manyfold`     | 3D model library                                 | `manyfold`, internal                        |
| `miniflux`     | RSS reader; CloudNativePG                        | `miniflux`, internal                        |
| `nextcloud`    | File sync; CloudNativePG, Valkey, S3; Pocket ID  | `files`, internal                           |
| `onlyoffice`   | Document Server, the editor behind Nextcloud     | `office`, internal                          |
| `paperless`    | Document management; documents on NFS            | `paperless`, internal                       |
| `thelounge`    | IRC client                                       | `thelounge`, internal                       |
| `trusttracker` | Static site                                      | `trusttracker.cadshosting.com`, public      |

Nextcloud signs in through Pocket ID (`nextcloud` client, group `nextcloud-users`) with the `user_oidc` app;
the local login stays for `admin`. A start-up hook in the HelmRelease installs the app and writes the provider
into Nextcloud's database. The Nextcloud account is the user's `nextcloud_uid` custom claim in
`pocket-id-provision`, not the username, which users can change themselves. A new user needs the group and
that claim; the account is created at the first login. Members of the Pocket ID group `nextcloud-admins` are Nextcloud
admins: each login adds them to Nextcloud's `admin` group or removes them from it, so a change made in Nextcloud does not last.

Nextcloud keeps file contents in the RustFS bucket `nextcloud` on `nas`, as objects named `urn:oid:<fileid>`. File names and
folders exist only in its CloudNativePG database, so neither is of use without the other, and nothing else may write to the
bucket. The volume holds the code and `config.php`, which has the instance's own secrets. `db.config.php` takes the database login from the
environment, because CloudNativePG makes a new password when it recovers a cluster. Valkey is needed for upload speed too: without it Nextcloud writes every
large upload twice.

The desktop client uploads one large file at about 57 MB/s over Wi-Fi (2026-12-24): it sends 100 MB pieces one after the other, and each takes about 0.9 s in Nextcloud and the S3 service of that day (Garage)
plus the time on the network. nginx has to receive a piece in full first (`fastcgi_request_buffering on`), which Nextcloud's documentation requires for uploads.

Nextcloud opens office documents with OnlyOffice. Its `onlyoffice` app, installed by the same start-up hook, loads the editor from the
Document Server (`onlyoffice`) at `office.greyrock.io`, which only browsers and desktop programs use. The two pods talk to each other
through their Services: the server reads the file from Nextcloud and sends it back after the last person closes it. Nextcloud answers only
to names in `trusted_domains` (`proxy.config.php`), so its Service name is listed there. The settings are in `onlyoffice.config.php` in the HelmRelease, and a value saved on Nextcloud's admin page
overrides them. `php occ onlyoffice:documentserver --check` in the Nextcloud pod tests both directions. The Document Server keeps nothing
between restarts, and its network policy allows it Nextcloud only, so a document cannot pull in images by URL and there are no plugins.
OnlyOffice's desktop program uses the same server through "Connect to cloud".

Nextcloud sends mail through SMTP2GO with its own SMTP user, as `no-reply@greyrock.io`.

| Name at the issuer | Issuer | Stored at | Used by |
| --- | --- | --- | --- |
| none (random value) | generated, not issued | `op://Kubernetes/onlyoffice/jwt_secret` | the link between `onlyoffice` and `nextcloud`; both ends need the same value |
| SMTP user `greyrock-nextcloud` | SMTP2GO, Sending > SMTP Users | `op://Kubernetes/nextcloud-smtp2go/password` | Nextcloud, for sending mail |

## network

| App                         | What it is                                                                  | Hostname / gateway          |
| --------------------------- | --------------------------------------------------------------------------- | --------------------------- |
| `bind`                      | `greyrock.io` for home: one primary, two secondaries; no client uses it yet ([BIND in the cluster](network/dns-dhcp.md#bind-in-the-cluster)) | `10.1.25.45`, `10.1.25.46` |
| `envoy-gateway`             | The `envoy-internal` and `envoy-external` gateways ([platform](platform.md#gateways-and-routes)) | `ingress-int`, `ingress-ext` |
| `external-dns`              | Publishes route names to Technitium, BIND and deSEC                         | none                        |
| `multus`                    | Extra VLAN interfaces for pods                                              | none                        |
| `netbox`                    | Network source of truth ([NetBox](network/netbox.md)); CloudNativePG        | `netbox`, internal          |
| `netbox-inbound`            | Hourly sync from the devices into NetBox                                    | none                        |
| `unimus`                    | Network device configuration backups; CloudNativePG                         | `unimus`, internal          |
| `unleashed-backup`          | Daily backup of the Wi-Fi controller ([README](../kubernetes/apps/network/unleashed-backup/README.md)) | none |
| `unleashed-voucher-manager` | Guest Wi-Fi voucher portal, the only internal route guests can reach        | `voucher`, internal         |
| `echo-server`               | Test endpoint                                                               | `echo-server`, internal     |
| `internal-greyrock-io-cert` | The `*.internal.greyrock.io` certificate                                    | none                        |
| `*-cert-updater-*`          | CronJobs that push that certificate to BMCs, cameras, the doorbell, JetKVM, the printer and the Wi-Fi controller | none |

| Name at the issuer | Issuer | Stored at | Used by |
| --- | --- | --- | --- |
| none (random value) | generated, not issued | `op://Kubernetes/nix-config-webhook/token` | the push webhook on `github.com/greyrock-labs/nix-config` and the Flux Receiver `network/nix-config`; both ends need the same value |
