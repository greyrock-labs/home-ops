# Scrypted NVR

Scrypted NVR records the cameras on kerfuffle and runs as a **cluster server**. Object
detection and video decoding run on a **Mac mini cluster worker** (CoreML), not on the
kerfuffle GPU. AI event summaries come from Gemini.

## Layout

| Piece                 | Where                                                                            |
| --------------------- | -------------------------------------------------------------------------------- |
| Cluster server        | This HelmRelease, on kerfuffle (recordings, camera ingest, UI)                   |
| Detection worker      | Mac mini, Scrypted desktop app, worker name `mac-mini`                           |
| Recordings            | Two 24 TB drives on kerfuffle (Talos user volumes `nvr-0`, `nvr-1`)              |
| Object detection      | CoreML plugin, runs on the Mac (Apple Neural Engine)                             |
| AI summaries          | Scrypted NVR → AI Summary, Gemini (`gemini-3.1-flash-lite-preview`)              |
| Gemini usage          | `observability/stackdriver-exporter`, Grafana dashboard `gemini-scrypted`        |

The signed-in Scrypted app sends its control traffic (login, events, stream setup) through
the Cloud plugin's Cloudflare tunnel; it shows in the server log as `127.0.0.1`. Live video is WebRTC and goes direct
on the home network (`Connection is local network: true`), so it does not use the cable
upload.

## Cameras

The cameras are on VLAN 60; their names and addresses are in NetBox.

Hikvision settings set on the cameras themselves (via ISAPI or the camera UI):

- Motion detection enabled, sensitivity 60, full-frame grid.
- White balance **AWB1** on all three.
- Garage cameras: supplement light mode Smart (IR, white light on events).
- Smart Supplement Light on. It is not `supplementLightMode` in ISAPI and is not in the
  image capabilities; set it in the camera UI.

ISAPI notes: user `admin`, passwords in 1Password (Kubernetes vault, one item per camera,
the same ones `camera-cert-updater-hikvision` uses). Use digest auth against the hostname
(`*.internal.greyrock.io`), the way `push-certs.py` does.

## Cluster mode

### Server (this HelmRelease)

- `SCRYPTED_CLUSTER_MODE=server`, `SCRYPTED_CLUSTER_LABELS=storage`,
  `SCRYPTED_CLUSTER_ADDRESS=10.1.10.2`.
- `SCRYPTED_CLUSTER_SECRET` from 1Password `scrypted` → `cluster-secret` (Kubernetes vault)
  via `externalsecret.yaml`.
- Workers connect to port **10556**. Scrypted requires server and workers on the same
  network with no NAT or firewall between them, which is why the Mac is on VLAN 10 with
  the server's internal address. 10.1.10.2 is a DHCP reservation in NetBox
  (`Scrypted (Internal)`) for the pod's fixed MAC.
- No GPU claim; detection runs on the Mac mini worker.

### Mac mini worker

1. Install the Scrypted desktop app (required for Scrypted NVR on a Mac) and sign in with
   the Scrypted account. On first run choose **Server Mode** and **Skip** the NVR storage
   directory. Server Mode plus the `.env` below is what makes it join as a worker; Viewer
   Mode only shows cameras.
2. Write `~/.scrypted/volume/.env` (the secret comes straight from 1Password):

   ```sh
   mkdir -p ~/.scrypted/volume
   printf 'SCRYPTED_CLUSTER_MODE=client\nSCRYPTED_CLUSTER_SERVER=10.1.10.2\nSCRYPTED_CLUSTER_SECRET=%s\nSCRYPTED_CLUSTER_LABELS=compute,transcode,@scrypted/coreml\nSCRYPTED_CLUSTER_WORKER_NAME=mac-mini\n' "$(op read op://Kubernetes/scrypted/cluster-secret)" > ~/.scrypted/volume/.env
   ```

3. Restart the app. The server logs `Cluster client authenticated. ::ffff:10.1.10.16`
   with labels `compute, transcode, @scrypted/coreml, arm64, darwin`, and **Plugins →
   Cluster Processes → Workers** lists `mac-mini`.
4. Install **CoreML Object Detection** (`@scrypted/coreml`) from Plugins on the server; it
   is forked to the Mac automatically. Do not install OpenVINO: with no worker labelled
   `@scrypted/openvino` it fails to start and every camera's analysis times out.
5. So the worker survives reboots: FileVault off, **Users & Groups → Automatically log in
   as**, and the Scrypted app in **Login Items**. The app only runs in a logged-in session.

`op` on macOS 27 needs **Privacy & Security → Files & Folders → Terminal → "Data shared by
1Password"** turned on, or it reports "No accounts configured" even with the app
integration enabled.

While the Mac is offline, detection is off (cameras log `no worker found for cluster labels
{"require":["compute"]}`); recording continues on kerfuffle.

## Gemini

- Scrypted NVR → Settings → **AI Summary**: AI Provider Cloud, Cloud LLM Provider Gemini,
  model `gemini-3.1-flash-lite-preview`. The API key is stored only in that setting.
- It summarizes events after they end (about two minutes later, several images per event)
  and writes notification titles; it does not describe each detection. Instant "Person
  Detected" notifications do not involve Gemini.
- Google Cloud project `scrypted` (`gen-lang-client-0278640389`). A $5/month budget on the
  billing account emails at 50/90/100%.
- Usage: Grafana → Gemini → **Gemini API (Scrypted)**. Google reports request counts only,
  no tokens; cost comes from the budget email. See `observability/stackdriver-exporter`
  for the metric caveats (`exported_service` label; aggregated deltas need
  `max_over_time(x[w]) - x offset w`, not `increase()`).

## Checks

```sh
# Worker joined, and which labels it has
kubectl -n home-automation logs deploy/scrypted --since=10m | grep -A10 'Cluster client authenticated'

# Detection results and errors
kubectl -n home-automation logs deploy/scrypted --since=30m | grep -E 'Detected \(moving\)|ended with error|no worker found'

# Cloud plugin tunnel health (every 2 minutes)
kubectl -n home-automation logs deploy/scrypted --since=10m | grep -A2 'Performing health check'
```
