# AgentGateway model catalogue

## Central model metadata

The Gateway's built-in v1.8.1 catalogue remains authoritative wherever the
upstream model ID matches. Fixed model transformations prevented v1.8.1 from
associating several concrete models with those entries, so the ChatGPT
routes now use reversible transformations. This keeps the same
upstream IDs while enabling model discovery. Mistral Small uses the same
approach; Mistral Large has a separate overlay entry because its upstream ID
ends in `-0` while the built-in catalogue key does not.

`config/model-catalog.yaml` adds metadata only where the v1.8.1 catalogue has
no matching entry: Mistral Large's upstream ID and GPT-6.3 Astra. It also narrows
Mistral Large and Small's preferred endpoint lists to the Chat Completions
API configured by these routes. AgentGateway
deep-merges overlay fields into matching built-in entries, preserving rates,
cache rates, tiers, and descriptive fields that the overlay omits.
The overlay rates and capabilities come from their documented model sources.
GPT-6.3 Astra's token and capability metadata comes from its OpenAI model
reference; its per-token API rates are omitted because this route uses
CLIProxyAPI's ChatGPT subscription path, not OpenAI API billing.

Virtual aliases currently use weighted routing with one
target at weight 1. This keeps today's routing behavior and lets AgentGateway
resolve metadata through the virtual target.

The authenticated `/v1/models` endpoint must be checked after Flux applies
this change. Existing clients may cache model lists,
so refresh their model catalogue or restart them after rollout.

The in-cluster OpenAI-compatible base URL is `http://agentgateway.ai.svc.cluster.local:8080/v1`. Clients normally use the virtual identifiers below. The concrete identifiers still select a specific provider. GPT names retain their version punctuation. The longer Mistral aliases distinguish the model family from the existing provider identifiers.

| Model | Upstream provider | Upstream ID | Concrete ID | Preferred virtual ID | Target at weight 1 | API |
| --- | --- | --- | --- | --- | --- | --- |
| GPT-6 Luna | ChatGPT via CLIProxyAPI | `gpt-6-luna` | `chatgpt/gpt-6-luna` | `gpt/gpt-6-luna` | `chatgpt-gpt-6-luna` | Responses, Chat Completions |
| GPT-6.1 Sol | ChatGPT via CLIProxyAPI | `gpt-6.1-sol` | `chatgpt/gpt-6.1-sol` | `gpt/gpt-6.1-sol` | `chatgpt-gpt-6-1-sol` | Responses, Chat Completions |
| GPT-6.2 Sol | ChatGPT via CLIProxyAPI | `gpt-6.2-sol` | `chatgpt/gpt-6.2-sol` | `gpt/gpt-6.2-sol` | `chatgpt-gpt-6-2-sol` | Responses, Chat Completions |
| GPT-6.3 Astra | ChatGPT via CLIProxyAPI | `gpt-6.3-astra` | `chatgpt/gpt-6.3-astra` | `gpt/gpt-6.3-astra` | `chatgpt-gpt-6-3-astra` | Responses, Chat Completions |
| Mistral Large 4 | Mistral | `mistral-large-4-0` | `mistral/large-4` | `mistral/mistral-large-4` | `mistral-large-4` | Chat Completions |
| Mistral Small 4 | Mistral | `mistral-small-2603` | `mistral/small-4` | `mistral/mistral-small-4` | `mistral-small-4` | Chat Completions |

Virtual aliases use weighted routing with one target at weight 1. With one target, this preserves the current provider choice and does not add gateway-level retries or failover. Mistral Small still maps absent or `none` reasoning effort to `none`, and other values to `high`. GPT-6 models continue through CLIProxyAPI. Revisit this workaround and return to native failover once the upstream pinned-target metadata fix is available in a stable AgentGateway release. Before adding multiple weighted targets, verify checkpoint, adapters, quantization, limits, modalities, tool and reasoning behavior, API formats, privacy, and access policy. [AgentGateway virtual model routing](https://agentgateway.dev/docs/kubernetes/latest/documentation/llm/models/virtual/), [v1.8.1 controller source](https://github.com/agentgateway/agentgateway/blob/v1.8.1/controller/pkg/agentgateway/translator/model_collections.go), [upstream pinned-target fix](https://github.com/agentgateway/agentgateway/pull/4659)

## Manifest layout and observability

Concrete models and provider credentials live in `config/models/chatgpt/` and `config/models/mistral/`. Each concrete model has its own file. All provider-independent aliases live in `config/models/virtual-models.yaml`.

Strict client API-key authentication and the 2,000,000-token-per-minute local budget are shared across aliases and keyed by `apiKey.client`. The Hermes client may POST only to the virtual aliases listed in `config/agentgatewaypolicy.yaml`, never to a concrete provider ID. Each client uses its own gateway credential. The chart enables its native proxy PodMonitor and Grafana dashboard (folder AgentGateway), and the network policy gives Prometheus access to the metrics port. Metrics include request counts, status, latency, token usage, cache counts when supplied, time to first token, and time per output token. The added `llm_client` label identifies authenticated applications, while the metadata-only access log includes the requested alias and the client. Built-in model labels capture the provider and upstream model the gateway sees. This configuration enables no content logging, request capture, or trace export. Gateway cost estimates depend on its catalogue and returned usage, and do not enforce a dollar limit. [AgentGateway telemetry](https://agentgateway.dev/blog/2026-12-01-agentgateway-v1.8.1/)

## Clients and rollout

- KGuardian uses `mistral/mistral-small-4` in GitOps. Its Flux Kustomization already depends on the AgentGateway configuration.
- Hermes already uses the AgentGateway base URL. Its model choices live in persistent profiles (`/opt/data/config.yaml` and `/opt/data/profiles/*/config.yaml` on its PVC), and they must name virtual IDs: `gpt/gpt-6-luna` and `mistral/mistral-small-4` in place of `chatgpt/gpt-6-luna` and `mistral/small-4`. Workshop can default to `gpt/gpt-6.2-sol` with `gpt/gpt-6.3-astra` for explicitly selected work.
- Kritika review and confidence use the AgentGateway OpenAI-compatible provider and `gpt/gpt-6-luna`, served by the existing CLIProxyAPI concrete model.
- Existing ChatGPT/Codex training settings apply to CLIProxyAPI. Mistral documents separate training and retention controls and generally retains eligible API input and output for 30 days unless ZDR applies. Those provider account settings were outside this change. [OpenAI data controls](https://help.openai.com/en/articles/5722486-how-your-data-is-used-to-improve-model-performance), [Mistral privacy policy](https://legal.mistral.ai/terms/privacy-policy/), [Mistral governance](https://docs.mistral.ai/studio/governance)

## Post-deployment checks

Confirm the approved revision reached Flux, then verify the route and model status.

```sh
flux get kustomizations -n ai
kubectl -n ai describe httproute agentgateway-llm
kubectl -n ai get agentgatewaymodels
kubectl -n ai port-forward svc/agentgateway 18080:8080
```

In another shell, run the following with an OpenBao token that can read `kv/cluster-push/`. Headers travel through stdin. Use synthetic prompts only. Check both pairs for matching upstream model IDs and usage, and check that the unauthenticated request returns 401.

```sh
set +x
gateway=http://127.0.0.1:18080/v1
gateway_call() {
  bao kv get -field=credential kv/cluster-push/agent-gateway-hermes |
    awk 'NF { print "Authorization: Bearer " $0 }' |
    curl --disable -fsS --max-time 60 --header @- "$@"
}
curl --disable -sS -o /dev/null -w '%{http_code}\n' "$gateway/models"
gateway_call "$gateway/models" | jq -r '.data[].id' | sort

payload=$(jq -nc '{model:"gpt/gpt-6-luna",input:"Reply OK."}')
gateway_call -H 'Content-Type: application/json' --data "$payload" \
  "$gateway/responses" | jq '{model,usage}'
for model in mistral/small-4 mistral/mistral-small-4; do
  payload=$(jq -nc --arg model "$model" \
    '{model:$model,messages:[{role:"user",content:"Reply OK."}],max_tokens:16}')
  gateway_call -H 'Content-Type: application/json' --data "$payload" \
    "$gateway/chat/completions" | jq '{model,usage}'
done
```

With the Hermes key, `mistral/small-4` returns 403 and `mistral/mistral-small-4` succeeds. The discovery list is shared and can include models the application cannot invoke.

## Rollback

To roll back the alias migration, restore KGuardian's `values.ai.model` to `mistral/small-4`, restore any manually migrated client references (the Hermes profiles), and confirm those clients are serving traffic before removing the virtual model file and its Kustomization entry. Flux prunes removed resources after the rollback revision reaches the mirror and reconciles.
