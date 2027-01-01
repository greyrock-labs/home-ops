set default-list
set default-script
set no-exit-message
set quiet
set script-interpreter := ['bash', '-euo', 'pipefail']
set shell := ['bash', '-euo', 'pipefail', '-c']

kubernetes_dir := justfile_dir() + '/kubernetes'
bootstrap_dir := kubernetes_dir + '/bootstrap'
# The nodes come from their files, not from the Talos client configuration, which the bootstrap writes itself.
controllers := `find "$(git rev-parse --show-toplevel)/kubernetes/talos/nodes/controlplane" -name '*.yaml.j2' -printf '%f\n' 2>/dev/null | sed 's/\.yaml\.j2$//' | sort | xargs`
workers := `{ find "$(git rev-parse --show-toplevel)/kubernetes/talos/nodes/workers" -name '*.yaml.j2' -printf '%f\n' 2>/dev/null | sed 's/\.yaml\.j2$//' | sort | xargs; } || true`
controller := `find "$(git rev-parse --show-toplevel)/kubernetes/talos/nodes/controlplane" -name '*.yaml.j2' -printf '%f\n' 2>/dev/null | sed 's/\.yaml\.j2$//' | sort | head -n 1`
# Every Deployment that writes to a backed-up volume or a database (docs/cluster-rebuild.md). crowdsec stays up, since the
# gateways ask it about every request.
app_namespaces := "auth dev downloads home-automation kritika-system media selfhosted"
network_apps := "netbox netbox-worker unimus"

[confirm('Bootstrap cluster? [y|N]')]
[doc('Bootstrap a Talos & Kubernetes cluster end-to-end')]
cluster: talos kubernetes (kubeconfig "node") base dns onepassword apps kubeconfig

[private]
talos:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    talosctl config context home-ops || just log fatal "The Talos client configuration has no context home-ops" "stage" "{{ recipe_name() }}"
    talosctl config endpoint {{ controllers }}
    talosctl config node {{ controllers }} {{ workers }}
    for n in {{ controllers }} {{ workers }}; do
      if ! op=$(just --yes talos apply-node "$n" --insecure 2>&1); then
        if [[ "$op" == *"certificate required"* ]]; then
          just log info "Talos already configured, skipping apply of config" "stage" "{{ recipe_name() }}" "node" "$n"
          continue
        fi
        # The cluster comes up without a worker, so one that is not in maintenance mode yet does not stop it.
        if [[ " {{ workers }} " == *" $n "* ]]; then
          just log error "Worker not configured: run 'just talos apply-node $n --insecure' once it is in maintenance mode" "stage" "{{ recipe_name() }}" "node" "$n" "output" "$op"
          continue
        fi
        just log fatal "Failed to apply Talos configuration" "stage" "{{ recipe_name() }}" "node" "$n" "output" "$op"
      fi
    done

[private]
kubernetes:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    until op=$(talosctl -n "{{ controller }}" bootstrap 2>&1 || true) && [[ "$op" == *"AlreadyExists"* ]]; do
      just log info "Kubernetes bootstrap in progress. Retrying in 5 seconds..." "stage" "{{ recipe_name() }}"
      sleep 5
    done

[private]
kubeconfig lb="cilium":
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    if ! talosctl kubeconfig -n "{{ controller }}" -f --force-context-name home-ops {{ justfile_dir() }}; then
      just log fatal "Failed to fetch kubeconfig" "stage" "{{ recipe_name() }}"
    fi
    if [[ "{{ lb }}" != "cilium" ]]; then
      if ! kubectl config set-cluster home-ops --server "https://{{ controller }}:6443"; then
        just log fatal "Failed to set kubectl cluster server address" "stage" "{{ recipe_name() }}"
      fi
    fi

[private]
base: api-ready nodes-ready
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    if ! helmfile -f "{{ source_directory() }}/helmfile/crds.yaml" template -q | yq ea -r -e 'select(.kind == "CustomResourceDefinition")' | kubectl apply --server-side --force-conflicts -f -; then
        just log fatal "Failed to apply base crds" "stage" "{{ recipe_name() }}"
    fi

# The names of the NixOS hosts' services (bao, s3, registry, dns-01, ...) before external-dns starts. It owns their records
# from before the rebuild and runs with `policy: sync`, so without this DNSEndpoint it deletes them, and OpenBao, S3 and
# its own DNS provider stop resolving. Flux takes both objects over (nix-config-dns, externaldns-technitium).
[private]
dns:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    oci="{{ kubernetes_dir }}/apps/network/external-dns/technitium/ocirepository.yaml"
    url="$(yq -r -e '.spec.url' "${oci}")"
    version="$(yq -r -e '.spec.ref.tag' "${oci}")"
    if ! helm show crds "${url}" --version "${version}" | kubectl apply --server-side --force-conflicts -f -; then
        just log fatal "Failed to apply external-dns crds" "stage" "{{ recipe_name() }}"
    fi
    kubectl wait --for=condition=Established --timeout=1m crd/dnsendpoints.externaldns.k8s.io
    kubectl create namespace network --dry-run=client -o yaml | kubectl apply --server-side -f -
    if ! curl -fsSL --retry 5 https://raw.githubusercontent.com/greyrock-labs/nix-config/main/kubernetes/dns/dnsendpoint.yaml \
        | kubectl -n network apply --server-side --force-conflicts -f -; then
        just log fatal "Failed to apply the DNSEndpoint of nix-config" "stage" "{{ recipe_name() }}"
    fi

# Connect cannot read its own credentials from 1Password, so the owner's `op` does. Flux does not manage this Secret.
[doc("Write 1Password Connect's credentials and token to the cluster, from the owner's 1Password")]
onepassword:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    if ! credentials="$(op document get "home-ops-connect Credentials File" --vault Infrastructure)" || ! jq -e .verifier <<< "${credentials}" >/dev/null; then
        just log fatal "Failed to read Connect's credentials file" "stage" "{{ recipe_name() }}"
    fi
    if ! token="$(op item get "home-ops-connect Access Token: home-ops-connect" --vault Infrastructure --fields label=credential --reveal)" || [[ "${token}" != ey* ]]; then
        just log fatal "Failed to read Connect's token" "stage" "{{ recipe_name() }}"
    fi
    kubectl create namespace external-secrets --dry-run=client -o yaml | kubectl apply --server-side -f -
    if ! kubectl -n external-secrets create secret generic onepassword-connect-secret --dry-run=client -o yaml \
        --from-file=1password-credentials.json=<(printf '%s' "${credentials}") --from-file=token=<(printf '%s' "${token}") \
        | kubectl apply --server-side --force-conflicts -f -; then
        just log fatal "Failed to write the Secret onepassword-connect-secret" "stage" "{{ recipe_name() }}"
    fi

[private]
apps:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    if ! CONTROL_PLANE_NODES="{{ controllers }}" helmfile -f "{{ source_directory() }}/helmfile/apps.yaml" sync --hide-notes; then
        just log fatal "Failed to sync helmfile" "stage" "{{ recipe_name() }}"
    fi

# Wait until every apiserver answers /readyz. Helm and kubectl calls after this stage are not retried.
[private]
api-ready:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    for n in {{ controllers }}; do
        until [[ "$(curl -ks -o /dev/null -w '%{http_code}' --connect-timeout 2 "https://${n}:6443/readyz")" == "200" ]]; do
            just log info "Waiting for kube-apiserver. Retrying in 5 seconds..." "stage" "{{ recipe_name() }}" "node" "$n"
            sleep 5
        done
    done

# Wait until every control plane node has registered. It becomes Ready once the CNI is healthy. Workers join on their own.
[private]
nodes-ready:
    just log info "Running stage..." "stage" "{{ recipe_name() }}"
    for n in {{ controllers }}; do
        until kubectl get node "$n" &>/dev/null; do
            just log info "Waiting for the node to register. Retrying in 5 seconds..." "stage" "{{ recipe_name() }}" "node" "$n"
            sleep 5
        done
    done

# Flux goes first, or it would start the apps again; the autoscalers go too, because they scale from 0. Suspending a CronJob
# does not stop a Job it has already started, so the recipe waits for those, and for every app's pods to be gone.
[confirm('Stop Flux and every app, before a planned rebuild? [y|N]')]
[doc('Before a planned rebuild: stop Flux, the CronJobs and every app that writes data')]
stop-apps:
    mark="rebuild.greyrock.io"
    # last-backup needs it, so find out before anything stops.
    kubectl kopiur --version >/dev/null || just log fatal "The kubectl kopiur plugin is missing (installed with krew)"
    kubectl -n flux-system scale deployment --all --replicas=0
    kubectl -n flux-system wait pod --all --for=delete --timeout=3m
    cronjobs="$(kubectl get cronjobs -A -o json | jq -r '.items[] | select(.spec.suspend != true) | "\(.metadata.namespace) \(.metadata.name)"')"
    while read -r ns name; do
        [[ -n "$name" ]] || continue
        kubectl -n "$ns" patch cronjob "$name" --type merge -p "{\"metadata\":{\"annotations\":{\"$mark/suspended\":\"true\"}},\"spec\":{\"suspend\":true}}" </dev/null
    done <<< "$cronjobs"
    just k8s-bootstrap wait-jobs
    stop() {
        local ns="$1" name="$2" replicas="$3"
        [[ "$replicas" == 0 ]] && return
        kubectl -n "$ns" annotate deployment "$name" "$mark/replicas=$replicas" --overwrite </dev/null
        kubectl -n "$ns" scale deployment "$name" --replicas=0 </dev/null
    }
    for ns in {{ app_namespaces }}; do
        kubectl -n "$ns" delete hpa --all
        deployments="$(kubectl -n "$ns" get deployments -o json | jq -r '.items[] | "\(.metadata.name) \(.spec.replicas)"')"
        while read -r name replicas; do stop "$ns" "$name" "$replicas"; done <<< "$deployments"
    done
    for name in {{ network_apps }}; do
        stop network "$name" "$(kubectl -n network get deployment "$name" -o jsonpath='{.spec.replicas}')"
    done
    # Everything but the databases and the pods of Jobs, which wait-jobs covers.
    for ns in {{ app_namespaces }}; do
        kubectl -n "$ns" wait pod -l '!cnpg.io/cluster,!batch.kubernetes.io/job-name' --for=delete --timeout=5m
    done
    for name in {{ network_apps }}; do
        selector="$(kubectl -n network get deployment "$name" -o json | jq -r '.spec.selector.matchLabels | to_entries | map("\(.key)=\(.value)") | join(",")')"
        kubectl -n network wait pod -l "$selector" --for=delete --timeout=5m
    done
    just k8s-bootstrap wait-jobs
    just log info "Every app that writes data has stopped; the databases keep running"

# Unfinished Jobs anywhere, except kopiur's own (backups and checks of the repository), whatever their age or cause.
[private]
wait-jobs:
    for _ in {1..60}; do
        jobs="$(kubectl get jobs -A -o json | jq -r '.items[]
            | select([.status.conditions[]? | select((.type == "Complete" or .type == "Failed") and .status == "True")] | length == 0)
            | select([.metadata.ownerReferences[]? | select(.apiVersion | startswith("kopiur."))] | length == 0)
            | "\(.metadata.namespace)/\(.metadata.name)"')"
        [[ -n "$jobs" ]] || exit 0
        just log info "Waiting for unfinished Jobs" jobs "$(tr '\n' ' ' <<< "$jobs")"
        sleep 10
    done
    just log fatal "These Jobs have not finished in 10 minutes: look at them, then run stop-apps again" jobs "$(tr '\n' ' ' <<< "$jobs")"

[doc('Undo stop-apps, as long as nothing has been wiped or merged')]
start-apps:
    kubectl get deployments -A -o json \
        | jq -r '.items[] | select(.metadata.annotations["rebuild.greyrock.io/replicas"]) | "\(.metadata.namespace) \(.metadata.name) \(.metadata.annotations["rebuild.greyrock.io/replicas"])"' \
        | while read -r ns name replicas; do
            kubectl -n "$ns" scale deployment "$name" --replicas="$replicas" </dev/null
            kubectl -n "$ns" annotate deployment "$name" rebuild.greyrock.io/replicas- </dev/null
        done
    # Only the CronJobs that stop-apps suspended: one paused for another reason stays paused.
    kubectl get cronjobs -A -o json \
        | jq -r '.items[] | select(.metadata.annotations["rebuild.greyrock.io/suspended"]) | "\(.metadata.namespace) \(.metadata.name)"' \
        | while read -r ns name; do
            kubectl -n "$ns" patch cronjob "$name" --type merge \
                -p '{"metadata":{"annotations":{"rebuild.greyrock.io/suspended":null}},"spec":{"suspend":false}}' </dev/null
        done
    kubectl -n flux-system scale deployment --all --replicas=1
    just log info "Started. Flux puts the autoscalers back at its next reconciliation"

[doc('Before a planned rebuild: snapshot every app volume and back up every database, and wait for all of it')]
last-backup:
    failed=0
    stamp="$(date -u +%Y%m%d%H%M%S)"
    kubectl kopiur --version >/dev/null || just log fatal "The kubectl kopiur plugin is missing (installed with krew)"
    policies="$(kubectl get snapshotpolicies.kopiur.home-operations.com -A --no-headers | awk '{print $1, $2}')"
    clusters="$(kubectl get clusters.postgresql.cnpg.io -A --no-headers | awk '{print $1, $2}')"
    [[ -n "$policies" && -n "$clusters" ]] || just log fatal "No snapshot policy or no database found"
    while read -r ns name; do
        printf '%s\n' "apiVersion: postgresql.cnpg.io/v1" "kind: Backup" \
            "metadata: {name: ${name}-last-${stamp}, namespace: ${ns}}" \
            "spec: {method: plugin, cluster: {name: ${name}}, pluginConfiguration: {name: barman-cloud.cloudnative-pg.io}}" \
            | kubectl apply -f -
    done <<< "$clusters"
    # The start, by the cluster's clock and not the workstation's.
    read -r ns name <<< "$clusters"
    started="$(kubectl -n "$ns" get "backups.postgresql.cnpg.io/${name}-last-${stamp}" -o jsonpath='{.metadata.creationTimestamp}')"
    while read -r ns name; do
        kubectl kopiur -n "$ns" snapshot now --policy "$name" --name "${name}-last-${stamp}" --wait --timeout 60m </dev/null \
            || { failed=1; just log error "Snapshot failed" policy "$ns/$name"; }
    done <<< "$policies"
    while read -r ns name; do
        kubectl -n "$ns" wait "backups.postgresql.cnpg.io/${name}-last-${stamp}" --for=jsonpath='{.status.phase}'=completed --timeout=30m </dev/null \
            || { failed=1; just log error "Database backup failed" cluster "$ns/$name"; }
    done <<< "$clusters"
    # What the repository on the NAS holds, asked of Kopia itself: this snapshot by its ID, or a complete one from after the
    # start, since the hourly schedule can take a newer one and retention keeps one per hour.
    stored="$(kubectl -n system exec deploy/nas-kopia-ui -c kopia-server -- kopia snapshot list --all --json \
        | jq -r --arg since "$started" '.[] | select((.incomplete // "") == "" and (.stats.errorCount // 0) == 0) | .id, (select(.startTime > $since) | "\(.source.userName)@\(.source.host)")')"
    while read -r ns name; do
        id="$(kubectl -n "$ns" get "snapshots.kopiur.home-operations.com/${name}-last-${stamp}" --ignore-not-found -o jsonpath='{.status.snapshot.kopiaSnapshotID}' </dev/null)"
        { [[ -n "$id" ]] && grep -qxF "$id" <<< "$stored"; } || grep -qxF "$name@$ns" <<< "$stored" \
            || { failed=1; just log error "No snapshot from this run or later in the repository" policy "$ns/$name"; }
    done <<< "$policies"
    [[ "$failed" == 0 ]] || just log fatal "Not everything is backed up: do not wipe anything"
    just log info "All snapshots and database backups are complete, and every snapshot is in the repository" stamp "$stamp"
