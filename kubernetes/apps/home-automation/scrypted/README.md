# Scrypted NVR

Scrypted NVR records the cameras on k8s-01 and runs as a **cluster server**. Object
detection and video decoding run on the **`scrypted-worker` cluster worker**, a pod on the
`k8s-03` node (OpenVINO on its Intel NPU), not on the k8s-01 GPU. AI event summaries come from Gemini.

## Layout

| Piece                 | Where                                                                            |
| --------------------- | -------------------------------------------------------------------------------- |
| Cluster server        | This HelmRelease, on k8s-01 (recordings, camera ingest, UI)                      |
| Detection worker      | `worker` controller of this HelmRelease on `k8s-03`, worker name `scrypted-worker` |
| Recordings            | Two 24 TB drives on k8s-01 (Talos user volumes `nvr-0`, `nvr-1`)                 |
| Object detection      | OpenVINO plugin, runs on the worker (Intel NPU)                                  |
| AI summaries          | Scrypted NVR → AI Summary, Gemini (`gemini-3.1-flash-lite-preview`)              |
| Gemini usage          | `observability/stackdriver-exporter`, Grafana dashboard `gemini-scrypted`        |

The signed-in Scrypted app sends its control traffic (login, events, stream setup) through
`nvr.greyrock.io` (below). Live video is WebRTC and goes direct on the home network
(`Connection is local network: true`), so it does not use the cable upload.

## Access from away

`nvr.greyrock.io` comes in through the [public edge](../../../../docs/network/public-edge.md) like every
other public app: `envoy-external` → the route `scrypted-nvr` (`app/nvr-httproute.yaml`) → the Scrypted
Cloud plugin's HTTPS port, 11443 on the `scrypted` Service. There is no Cloudflare tunnel. The plugin
stays installed because it does the Scrypted account sign-in and push notifications; the route goes to
its port and not to Scrypted's own because the plugin handles the sign-in callbacks itself. Its
certificate is self-signed, so `app/nvr-backend.yaml` skips verification.

`scrypted.greyrock.io` is the UI on the home network only.

These settings live in the plugin (Scrypted Cloud → Settings), not in this repository:

| Setting         | Value             |
| --------------- | ----------------- |
| Connection Mode | Custom Domain     |
| Hostname        | `nvr.greyrock.io` |
| Forward Port    | 11443             |
| Cloudflare      | off               |

A changed Forward Port only applies after the plugin is reloaded.

## Cameras

The cameras are on VLAN 60; their names and addresses are in NetBox.

Hikvision settings set on the cameras themselves (via ISAPI or the camera UI):

- Motion detection enabled, sensitivity 60, full-frame grid.
- White balance **AWB1** on all three.
- Garage cameras: supplement light mode Smart (IR, white light on events).
- Smart Supplement Light on. It is not `supplementLightMode` in ISAPI and is not in the
  image capabilities; set it in the camera UI.

ISAPI notes: user `admin`, passwords in 1Password (`op://Kubernetes/<camera>/password`, one item per camera,
the same ones `camera-cert-updater-hikvision` uses). Use digest auth against the hostname
(`*.internal.greyrock.io`), the way `push-certs.py` does.

## Cluster mode

### Server (this HelmRelease)

- `SCRYPTED_CLUSTER_MODE=server`, `SCRYPTED_CLUSTER_LABELS=storage`,
  `SCRYPTED_CLUSTER_ADDRESS=eth0`.
- `SCRYPTED_CLUSTER_SECRET` from `op://Kubernetes/scrypted` → `cluster-secret` via
  `externalsecret.yaml`; the worker reads the same Secret.
- Workers connect to port **10556** on the `scrypted` Service. Scrypted requires peers to reach
  each other with no NAT: the server checks that a worker's connection comes from the address the
  worker reports, and forks open connections to each other's addresses on random ports. So the
  cluster address is the pod address (`eth0`, which Scrypted resolves at start), and all cluster
  traffic stays on the pod network. The multus addresses (10.1.10.2 on Internal, 10.1.60.3 on
  Cameras) are not part of the cluster.
- No GPU claim; detection runs on the worker.

### Worker (`worker` controller)

1. A Deployment (`scrypted-worker`) on `k8s-03`, the node kept for it (label and taint
   `greyrock.io/workload=scrypted`; see `docs/platform.md`). It runs the server's image (the
   same YAML anchor, so Renovate bumps both) as a cluster client:
   `SCRYPTED_CLUSTER_MODE=client`,
   `SCRYPTED_CLUSTER_SERVER=scrypted.home-automation.svc.cluster.local:10556`,
   `SCRYPTED_CLUSTER_LABELS=compute,transcode,@scrypted/openvino`,
   `SCRYPTED_CLUSTER_WORKER_NAME=scrypted-worker`. Its address is found from its connection to
   the server (the pod address).
2. Devices without privileges (the namespace enforces the baseline Pod Security level): the iGPU
   through the `scrypted-gpu` DRA claim, the NPU as `npu.intel.com/accel` from
   `kube-system/intel-npu-plugin`. Its volume is an `emptyDir`: plugins and settings live on the
   server, which forks them to the worker.
3. The server logs `Cluster client authenticated.` from the worker's pod address with labels
   `compute, transcode, @scrypted/openvino, x64, linux`, and **Plugins → Cluster Processes →
   Workers** lists `scrypted-worker`.
4. **OpenVINO Object Detection** (`@scrypted/openvino`) is installed from Plugins on the
   server and forked to the worker by its label; it picks the NPU itself
   (`AUTO:NPU,GPU,CPU`). Nothing else carries that label, so it never runs on k8s-01,
   whose Arc A380 hung under OpenVINO. With no worker connected it fails to start and every
   camera's analysis times out.

While the worker is offline, detection is off (cameras log `no worker found for cluster labels
{"require":["compute"]}`); recording continues on k8s-01.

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
# Worker pod, its node and devices
kubectl -n home-automation get pod -l app.kubernetes.io/controller=worker -o wide

# Worker joined, and which labels it has
kubectl -n home-automation logs deploy/scrypted --since=10m | grep -A10 'Cluster client authenticated'

# Detection results and errors
kubectl -n home-automation logs deploy/scrypted --since=30m | grep -E 'Detected \(moving\)|ended with error|no worker found'

# Access from away, through the VPS: 200
curl -sS -o /dev/null -w '%{http_code}\n' --resolve nvr.greyrock.io:443:104.168.59.58 https://nvr.greyrock.io/_punch/cloudflared_callback
```
