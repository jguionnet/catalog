# kagent (crate)

[kagent](https://github.com/kagent-dev/kagent) on Agent Substrate, as a KubeVela 1.12 crate (needs 1.12.0-alpha.4 or later). This replaces the `experimental/addons/kagent` addon.

Deploy the `agent-substrate` crate first: this crate's database setup Job and RBAC live in `ate-system` and use its shared Postgres.

## Layout

| Path | Installs |
| --- | --- |
| `auxiliary/namespaces.yaml` | The `kagent` namespace. |
| `v1/auxiliary/10-base.yaml` | RBAC and the SQL ConfigMap for the database setup. |
| `v1/auxiliary/00-application.yaml` | The `kagent` Application: database setup Job, then the `kagent-crds` and `kagent` charts. |
| `v1/definitions/` | Components `agent`, `agent-template`, `model`, `mcp-server` and `harness`, traits `egress` and `mcp-endpoint` (see below). |
| `tests/` | Render and health tests for the definitions. |

## Definitions

Each writes one kagent `api.kagent.dev/v1alpha3` object, with parameters checked against the kagent 1.0.1 CRDs. `vela show kagent/v1/<name>` lists them.

| Name | Kind | Writes | Healthy when |
| --- | --- | --- | --- |
| `agent` | component | Agent: prompt, model, MCP servers, subagents, skills | `Ready=True` for the current generation |
| `agent-template` | component | AgentTemplate, for subagents and `agent.template` | always (no status) |
| `model` | component | ModelConfig; the API key only as a Secret reference | `Accepted` and `ResolvedRefs` True |
| `mcp-server` | component | RemoteMCPServer reachable by URL | `Accepted=True` (tools listed) |
| `harness` | component | Harness (`kagent`, `claude` or `codex`; no bring-your-own image) | always (no status) |
| `egress` | trait on `agent` | EgressPolicy `<component>-egress`, added to the Agent's `egressPolicyRefs` | always (no status) |
| `mcp-endpoint` | trait on `webservice` | RemoteMCPServer for the component's own Service | `Accepted=True` |
| `worker` | trait on agent-substrate's `workerpool` | the labels kagent selects workers by, on the WorkerPool | the pool's own health |

An Agent's Harness, AgentTemplates and EgressPolicies, and the Harness's WorkerPool, must be in the Agent's namespace. kagent resolves those references only there. A ModelConfig or RemoteMCPServer in another namespace works only when its `allowedNamespaces` admits the Agent's namespace. The chart creates its Harnesses, WorkerPool and default ModelConfig only in `kagent`. So an Application elsewhere brings its own `harness`, a `workerpool` (agent-substrate crate) with the `worker` trait, and a `model`. Without the trait the pool's workers start but kagent places no agent on them. [DESIGN-definitions.md](DESIGN-definitions.md) has the reasoning.

The rules the CRDs enforce with CEL (one prompt source, one auth method, provider settings only for the selected provider, and others) are repeated in the definitions, so `vela dry-run` refuses a bad Application with the reason, for example `undefined field: "systemPrompt and systemPromptFrom cannot both be set"`. CUE cannot raise an error of its own, so a failed check looks up a field that does not exist, and the field name is the message.

### Tests

```shell
uv run --no-project --with pyyaml python3 tests/run_tests.py [filter]
```

`tests/render/<case>/app.yaml` goes through `vela dry-run --offline`, with this crate's definitions and agent-substrate's (for `worker` on a `workerpool`). The output has to contain `expected.yaml`, or the run has to fail with each line of `error.txt`. `tests/health/*.yaml` evaluates a definition's `healthPolicy` with `cue` against a status, and its `customStatus` message when the case gives one. The runner is shared with agent-substrate: [`../tests/definition_tests.py`](../tests/definition_tests.py). These tests prove the templates and the CUE-side checks. Admission (the CRDs' own CEL) and the controller are not exercised.

## Model API key

The chart reads `valuesFrom` the Secret `kagent-provider-values` (key `values.yaml`, optional) in the `kagent` namespace. Create it outside Git, for example with External Secrets. A changed Secret is applied on the next reconcile of the `kagent` Application.

## Install

```shell
vela crate deploy agent-substrate --registry crates
vela crate deploy kagent --registry crates
```

## Differences from the addon

No parameters. Chart version `1.0.1`, provider `openAI` and model `gpt-5-mini` are fixed in `00-application.yaml`.

## Limitations

- **`pods/exec` for the database setup.** The setup Job runs `psql` inside the Postgres pod through `kubectl exec`, so a Role in `ate-system` grants `pods/exec` (create) to the Job's ServiceAccount. Since 0.3.0 the Role names the one Postgres pod, `kagent-postgresql-0`, so this needs `agent-substrate` 0.3.0 or later (Postgres as a StatefulSet). It stays after setup. A TLS admin client in a one-time Job would avoid it.
- The shared Postgres and snapshot store come from `agent-substrate`, which generates the snapshot store's keys.
- No install parameters: settings are fixed text (see [Crates vs addons](../README.md)).

## Not verified

`vela crate deploy --dry-run` renders with vela 1.12.0-alpha.4. The crate has not been installed on a cluster. The definitions pass the render and health tests and `vela def vet`; none has been applied to a cluster yet.
