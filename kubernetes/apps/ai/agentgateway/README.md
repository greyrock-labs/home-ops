# AgentGateway model catalogue

## Central model metadata

The gateway's built-in v1.8.1 catalogue remains authoritative wherever the
upstream model ID matches. `config/model-catalog.yaml` adds metadata only where
it has no matching entry: Claude Sonnet 5.6, at Anthropic and at OpenRouter, and
OpenRouter's Qwen4 35B-A3B. AgentGateway deep-merges overlay fields into
matching built-in entries.

The concrete models use reversible transformations, so their metadata keys
resolve to the upstream IDs: `anthropic/sonnet-5-6` to `claude-sonnet-5-6`,
`openrouter/claude-sonnet-5.6` to `anthropic/claude-sonnet-5.6`, and
`openrouter/qwen4-35b-a3b` to `qwen/qwen4-35b-a3b`.

Sonnet's `adaptive_thinking` tag makes the gateway translate a client's
`reasoning_effort` to Anthropic's effort setting instead of a token budget, which
Sonnet 5.6 rejects.

Qwen4's output limit is 32,768 tokens, the lowest among its configured eligible
OpenRouter endpoints. Its advertised input modality is text because image
support has not been verified across all eligible endpoints. Its pricing is
omitted because the configured endpoints have different rates; one model-level
rate would be misleading. No client is authorized to call Qwen4 today.

The in-cluster OpenAI-compatible base URL is `http://agentgateway.ai.svc.cluster.local:8080/v1`. Clients normally use the virtual identifiers below. The concrete identifiers still select a specific provider.

| Model | Upstream provider | Upstream ID | Concrete ID | Preferred virtual ID | Target | API |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Sonnet 5.6 | Anthropic | `claude-sonnet-5-6` | `anthropic/sonnet-5-6` | `anthropic/claude-sonnet-5-6` | `anthropic-sonnet-5-6`, priority 0 | Chat Completions |
| Claude Sonnet 5.6 | OpenRouter | `anthropic/claude-sonnet-5.6` | `openrouter/claude-sonnet-5.6` | `anthropic/claude-sonnet-5-6` | `openrouter-claude-sonnet-5-6`, priority 1 | Chat Completions |
| Qwen4 35B-A3B | OpenRouter | `qwen/qwen4-35b-a3b` | `openrouter/qwen4-35b-a3b` | `qwen/qwen4-35b-a3b` | `openrouter-qwen4-35b-a3b`, weight 1 | Chat Completions |

The Qwen4 alias uses weighted routing with one target, which adds no gateway-level retries or failover, and delegates provider failover to OpenRouter within its endpoint allowlist. Before adding targets to an alias, verify checkpoint, limits, modalities, tool and reasoning behavior, API formats, privacy, and access policy. [AgentGateway virtual model routing](https://agentgateway.dev/docs/kubernetes/latest/documentation/llm/models/virtual/)

## Claude Sonnet and its backup

`anthropic/claude-sonnet-5-6` goes to Anthropic directly and falls back to the same model at OpenRouter:

- Any error from Anthropic (status 400 or higher, or a failed connection) takes that target out for five minutes, longer after each repeat (`health` in `config/models/anthropic/sonnet-5-6.yaml`). The 4xx codes count because Anthropic answers a reached spend limit with a 400 and a billing problem with a 402.
- The `retry` in `config/agentgatewaypolicy.yaml` then repeats the same request once, and it goes to OpenRouter. An error in the request itself therefore costs one more failed call, at OpenRouter.
- A stream that breaks after it has started is not repeated.
- Requests at the backup are billed to OpenRouter. The metric label `gen_ai_system` shows which provider answered.
- Clients that send no output limit get 32,000 tokens at Anthropic; the gateway's own default is 4,096, thinking included.
- In v1.8.1 a failover alias may lack metadata in `/v1/models` ([upstream fix](https://github.com/agentgateway/agentgateway/pull/4659)). KGuardian does not read it.

Anthropic's own terms cover retention on the direct route; the zero-retention routing below applies only to OpenRouter.

The Anthropic API key is named `agent-gateway` at platform.claude.com (Settings, API keys, where it is revoked). It is stored in `kv/cluster/anthropic-agent-gateway` (`api_key`) and read by AgentGateway alone.

## OpenRouter privacy and routing

AgentGateway sends OpenRouter traffic using the `agentgateway-openrouter` ExternalSecret. The key is named `agent-gateway` at openrouter.ai (Settings, Keys, where it is revoked). It is stored in `kv/cluster/openrouter-agent-gateway` (`password`) and read by AgentGateway alone. The native OpenRouter provider uses `https://openrouter.ai/api/v1`. Its concrete models set the upstream model ID and overwrite the final `provider` object with ZDR, no data collection, and required endpoint support for all request parameters. OpenRouter still requires the account or key guardrail to enforce **ZDR only** so safety-retention endpoints are excluded. The policies discard caller-supplied model fallback, preset, plug-in, and storage options where those apply. The model policies limit both models to Chat Completions and model discovery, and apply equally when a virtual alias selects the target. [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

For Sonnet, the ordered allowlist is `google-vertex/global`, `amazon-bedrock`, the two endpoints OpenRouter lists with zero data retention and `safety_retention: false`.

For Qwen, the ordered allowlist is `featherless/bf16`, `coreweave/bf16`, `modal/fp8`. OpenRouter may fail over inside this list. All three endpoints were listed with `safety_retention: false`, a 1,048,576-token context, tool calling, reasoning, structured output, and implicit caching. Their advertised maximum outputs were 32,768, 943,718, and 262,144 tokens respectively. A client should use the lowest output ceiling if its requests must work across all three. The model accepts images, but endpoint image handling remains untested. [Qwen model catalogue](https://openrouter.ai/qwen/qwen4-35b-a3b), [OpenRouter ZDR registry](https://openrouter.ai/api/v1/endpoints/zdr)

Before rollout, assign a workspace-wide or key guardrail to the AgentGateway **inference** key, or set equivalent organization privacy defaults. Under **All other models**, enforce ZDR and select **ZDR only** so Safety Retention endpoints are excluded. Disable provider training and OpenRouter prompt/completion logging or publication opt-ins. If using a model allowlist for this key, allow `anthropic/claude-sonnet-5.6` and `qwen/qwen4-35b-a3b`. Set the shared prepaid spending limit in OpenRouter. The per-request ZDR flag can otherwise admit Safety Retention endpoints on self-serve accounts. The inference key cannot inspect guardrail assignments, so verify effective settings in the dashboard before sending real data. [OpenRouter privacy and model access](https://learn.openrouter.ai/courses/guardrails/control-model-access), [guardrail assignment API](https://openrouter.ai/docs/api/api-reference/guardrails/list-key-assignments)

## Manifest layout and observability

Concrete models and provider credentials live in `config/models/anthropic/` and `config/models/openrouter/`. Each concrete model has its own file. All provider-independent aliases live in `config/models/virtual-models.yaml`.

Strict client API-key authentication and the 2,000,000-token-per-minute local budget are shared across aliases and keyed by `apiKey.client`. Each client may POST only to the virtual aliases that `config/agentgatewaypolicy.yaml` lists for it. Each client uses its own gateway credential. The chart enables its native proxy PodMonitor and Grafana dashboard (folder AgentGateway), and the network policy gives Prometheus access to the metrics port. Metrics include request counts, status, latency, token usage, cache counts when supplied, time to first token, and time per output token. The added `llm_client` label identifies authenticated applications, while the metadata-only access log includes the requested alias and the client. Built-in model labels capture the provider and upstream model the gateway sees. This configuration enables no content logging, request capture, or trace export. OpenRouter's Activity page supplies the chosen inference sub-provider, internal failover details, and actual charges. Gateway cost estimates depend on its catalogue and returned usage, and do not enforce a dollar limit. [AgentGateway telemetry](https://agentgateway.dev/blog/2026-12-01-agentgateway-v1.8.1/)

## Clients and rollout

- KGuardian uses `anthropic/claude-sonnet-5-6` for Chat Completions. Its Flux Kustomization depends on the AgentGateway configuration. Change the configured model and the gateway's KGuardian allowlist together when switching models.

## Post-deployment checks

Confirm the approved revision reached Flux, then verify the route and model status.

```sh
flux get kustomizations -n ai
kubectl -n ai describe httproute agentgateway-llm
kubectl -n ai get agentgatewaymodels
kubectl -n ai wait --for=condition=Ready externalsecret/agentgateway-anthropic externalsecret/agentgateway-openrouter --timeout=90s
kubectl -n ai port-forward svc/agentgateway 18080:8080
```

In another shell, run the following with an OpenBao token that can read `kv/cluster-push/`. Headers travel through stdin. Use synthetic prompts only. Check the upstream model ID and usage, and check that the unauthenticated request returns 401.

```sh
set +x
gateway=http://127.0.0.1:18080/v1
gateway_call() {
  bao kv get -field=credential kv/cluster-push/agent-gateway-kguardian |
    awk 'NF { print "Authorization: Bearer " $0 }' |
    curl --disable -fsS --max-time 60 --header @- "$@"
}
curl --disable -sS -o /dev/null -w '%{http_code}\n' "$gateway/models"
gateway_call "$gateway/models" | jq -r '.data[].id' | sort
gateway_call "$gateway/models" | jq -e '
  .data[] | select(.id == "openrouter/qwen4-35b-a3b" or .id == "qwen/qwen4-35b-a3b") |
  {id, context_window, max_input_tokens, max_tokens, architecture, capabilities, supported_parameters, preferred_endpoints}'

for model in anthropic/sonnet-5-6 anthropic/claude-sonnet-5-6; do
  payload=$(jq -nc --arg model "$model" \
    '{model:$model,messages:[{role:"user",content:"Reply OK."}],max_tokens:1024}')
  gateway_call -H 'Content-Type: application/json' --data "$payload" \
    "$gateway/chat/completions" | jq '{model,usage}'
done
```

With the KGuardian key, `anthropic/sonnet-5-6` returns 403 and `anthropic/claude-sonnet-5-6` succeeds. The discovery list is shared and can include models the application cannot invoke.

## Rollback

To move KGuardian to another model, change both its `values.ai.model` and the gateway's KGuardian allowlist. Before removing virtual models, move any clients using those aliases to models they are authorized to call and confirm they are serving traffic. Flux prunes removed resources after the rollback revision reaches the mirror and reconciles.
