# kagent definitions: design

Status: implemented 2026-12-05 in `v1/definitions/` (render and health tests in `tests/`). Not yet applied to a cluster.

This proposes the components and traits the `kagent` module (and the `experimental/addons/kagent` addon on branch `addon/kagent`) ships, in place of today's pass-through `agent` component.

## Sources

- kagent chart and CRDs **1.0.1** (`oci://ghcr.io/kagent-dev/kagent/helm/kagent-crds`), pulled and read, and the Go types at tag `v1.0.1` (`go/api/v1alpha3`, `go/core/internal/translator/reference_policies.go`).
- kubevela/catalog#852 (`spire` addon): closed parameters, a validation file for cross-parameter checks, traits that patch by `patchKey`, generated traits when a definition needs addon parameters, and a README section for shared clusters.
- kubevela/skills: `kubevela-platform-engineer` (label every definition with `definition.oam.dev/provides`, search before adding, no duplicates) and `kubevela-defkit-author` (constraints in the schema, defaults that match the provider, health that reads every output, pitfalls 6, 15 and 18).
- kubevela-devex Definition Assistant skill: CUE 0.14, health policy templates, and trait composition patterns.

The defkit skill defaults to Go. These definitions are CUE, like every other definition in this repo and as the workspace rules require. The schema rules from the defkit skill still apply.

## What the CRDs force

All kinds are `api.kagent.dev/v1alpha3` and namespaced. The Go types decide what can be shared across namespaces:

| Kind | Referenced by | Reference | Across namespaces? |
| --- | --- | --- | --- |
| Harness | Agent `harnessRef` | `LocalObjectReference` | **No** |
| WorkerPool (`ate.dev/v1`) | Harness, SandboxTemplate `substrate.workerPoolRef` | `LocalObjectReference` | **No** |
| AgentTemplate | Agent `template.ref`, subagent `templateRef` | `LocalObjectReference` | **No** |
| EgressPolicy | Agent, SandboxTemplate `egressPolicyRefs` | `LocalObjectReference` | **No** |
| ModelConfig | Agent template `modelConfig`, Harness memory and summarizer | name + namespace | Yes, when its `allowedNamespaces` admits the Agent's namespace (default `Same`) |
| RemoteMCPServer | Agent template `tools[].mcp.server` | name + namespace | Yes, same rule |

So an Agent in an application namespace needs a Harness and a WorkerPool **in that namespace**. The chart creates `kagent-default`, `claude-default` and `codex-default` Harnesses and the `kagent-default` WorkerPool in the `kagent` namespace only. The chart's default ModelConfig sets no `allowedNamespaces`, so other namespaces cannot use it either. The `kagent-tool-server` RemoteMCPServer can be shared through the chart value `kagent-tools.remoteMCPServer.allowedNamespaces`.

Health signals: Agent has `Ready`, `Accepted`, `ResolvedRefs`, `Compatible`, `EgressPoliciesApplied` and `observedGeneration`. ModelConfig has `Accepted` and `ResolvedRefs`. RemoteMCPServer has `Accepted` and `discoveredTools`. ModelProviderConfig has `Ready` and `modelCount`. AgentTemplate, Harness and EgressPolicy have no status.

## Definitions

Names follow the module convention (`kagent/v1/<name>`). In the addon each gets a `kagent-` prefix.

### Components

| Name | Writes | Purpose | Health |
| --- | --- | --- | --- |
| `agent` | Agent | An agent: prompt, model, MCP tools, subagents, skills | `Ready=True` and `observedGeneration == generation`; message from `Ready`, plus `warnings` |
| `agent-template` | AgentTemplate | A reusable prompt, model and tool set, for subagents and `agent.template` | Exists |
| `model` | ModelConfig | A model on one provider, with its API key from a Secret | `Accepted=True` and `ResolvedRefs=True` |
| `mcp-server` | RemoteMCPServer | An MCP server reachable by URL | `Accepted=True`; status lists the tool count |
| `harness` | Harness (+ WorkerPool) | The runtime agents in this namespace run on | Harness has no status, so the WorkerPool's readiness; see the open decision below |

Not proposed now: ModelProviderConfig (platform object, model discovery, belongs to the install), SandboxTemplate (no use case yet), and a separate `egress-policy` component (the `egress` trait covers it).

#### `agent`

Replaces the pass-through. The parameters are closed and match the CRD. Lists are flattened for authors and put back together into `template.inline.tools`:

```cue
parameter: {
	// +usage=Harness in this namespace that runs the agent.
	harness: *"kagent-default" | (string & !="")
	// +usage=An AgentTemplate in this namespace. Cannot be combined with the inline fields below.
	template?: string & !=""
	description?: string
	// +usage=ModelConfig to use. A ModelConfig in another namespace has to admit this one in its allowedNamespaces.
	model?: {
		name:       string & !=""
		namespace?: string
	}
	systemPrompt?: string
	// +usage=Object and key in this namespace that hold the system prompt (CRD systemPromptFrom; check its kind in the Go type). Cannot be combined with systemPrompt.
	systemPromptFrom?: {name: string, key: string}
	// +usage=RemoteMCPServers whose tools the agent may call. tools lists tool names and defaults to all of them.
	mcpServers?: [...{
		name:             string & !=""
		namespace?:       string
		tools?:           [...string]
		requireApproval?: bool
	}]
	// +usage=Agents this one can delegate to, each from an AgentTemplate in this namespace.
	subAgents?: [...{
		name:        string & !=""
		description: string & !=""
		template:    string & !=""
	}]
	skills?: [...#Skill]
	outputSchema?: {...}
	outputSchemaStrict?: bool
}
```

The rules the CRD enforces with CEL (`template` or inline, not both; `systemPrompt` or `systemPromptFrom`; `outputSchemaStrict` needs a schema) are also written into the template, so `vela dry-run` refuses them before the API server does.

`egressPolicyRefs` is not a parameter. It comes from the `egress` trait.

#### `model`

`provider` is the discriminator, with the CRD's enum and default (`OpenAI`). Each provider's settings sit under a key named after it, and CUE allows only the one that matches `provider`, as the CRD's CEL does. The API key is only ever a Secret reference: `apiKey: {secret, key}`, never a value. Bedrock and SAPAICore can work without one, as the CRD allows. `tokenPassthrough` and `actorJwt` are a `auth` choice of one. `allowedNamespaces` is exposed (`Same` by default), because sharing a model is the usual reason to create one in a team namespace.

The per-provider structs are long (11 providers). The first version covers OpenAI, AzureOpenAI, Anthropic, Bedrock and Ollama with closed structs, and the rest with an open `options: {...}` passed under the provider's key. Covering all of them later doesn't break anything.

#### `mcp-server`

`url`, `description` (required by the CRD), `protocol` (`STREAMABLE_HTTP` default), `timeout`, `sseReadTimeout`, `headersFrom` (Secret or ConfigMap only), `tls.disableVerify`, `auth` (`tokenPassthrough` or `actorJwt`), `allowedNamespaces`. The CRD's rules (no `tls` with an `http://` URL, no `Authorization` header with passthrough or `actorJwt`) are repeated in CUE.

#### `harness`

Needed in every namespace that runs agents. Parameters: `type` (`kagent`, `claude` or `codex`), `workerPool` (name, default the component's name), `snapshotLocation`, `env`, and for `kagent` `memory` (model ref and `ttlDays`) and `compaction`.

`byo` (any image and command) is left out on purpose: whoever writes an Application should not be able to choose what runs as the agent runtime. A platform can add it in its own definition.

### Traits

| Name | Applies to | Does | How |
| --- | --- | --- | --- |
| `egress` | `agent` | Lets the agent's runtime reach outside origins, with a credential injected by Substrate | Writes an EgressPolicy named `<component>-egress` as an extra output and patches `spec.egressPolicyRefs` with `+patchKey=name` |
| `worker` | `workerpool` (agent-substrate module) | Lets kagent place agents on the pool's workers | Patches the WorkerPool's `metadata.labels` with `kagent.dev/worker-pool-name` and `kagent.dev/worker-pool-namespace`; no parameters |
| `mcp-endpoint` | `webservice` and other Deployment/StatefulSet components | Registers the component's own Service as a RemoteMCPServer, so an MCP server deployed with KubeVela becomes an agent tool in one line | Extra output: RemoteMCPServer at `http://<component>.<namespace>.svc:<port><path>`; health `Accepted=True` |

`egress` parameters: `destinations: [...{origin, header?, prefix?, secret?: {name, key}}]`. The CRD forbids optional credentials and some headers, and both rules are written into the trait.

`mcp-endpoint` parameters: `port` (required), `path` (`/mcp`), `protocol`, `description` (required), `allowedNamespaces`. The trait's health has to include the RemoteMCPServer, or the component reports healthy before kagent has accepted it (skills pitfall 18).

`worker` exists because kagent finds workers by labels, not by the pool reference. For a Harness that names a pool, kagent's actor template selects workers whose labels are `kagent.dev/worker-pool-name=<pool>` and `kagent.dev/worker-pool-namespace=<namespace>` (`workerSelectorForPool`, kagent 1.0.1 `go/core/internal/substrate/actor_template.go`). Substrate gives each worker the labels of its WorkerPool's metadata, not of its pod template (`workersync`, substrate 1.0.0). The chart sets both labels on `kagent-default`. A pool without them starts its workers, but no kagent agent is placed on them and nothing reports why. The labels are kagent's convention, so they live in this module as a trait, and agent-substrate's `workerpool` stays generic. The pool does not need its own ServiceAccount: when `serviceAccount` is unset, Substrate creates and uses `ateworker`.

#### Not traits

Adding MCP tools or subagents to an agent through traits was considered and dropped. The elements of `tools[]` share no top-level key (`mcp` or `subAgent`), and KubeVela's list merge needs one (skills pitfall 6, kubevela/kubevela#2939). They stay `agent` parameters.

## Typical Application

```yaml
apiVersion: core.oam.dev/v1beta1
kind: Application
metadata:
  name: sre-agent
  namespace: team-a
spec:
  components:
    - name: team-a-pool
      type: workerpool            # agent-substrate module
      traits:
        - type: worker            # kagent places agents by these labels
    - name: kagent-default
      type: harness
      dependsOn: [team-a-pool]
      properties:
        type: kagent
        workerPool: team-a-pool
        snapshotLocation: s3://ate-snapshots/team-a/
    - name: gpt
      type: model
      properties:
        provider: OpenAI
        model: gpt-5-mini
        apiKey: {secret: openai, key: api-key}
    - name: k8s-docs
      type: webservice
      properties: {image: ghcr.io/example/k8s-docs-mcp:1.0, ports: [{port: 8080, expose: true}]}
      traits:
        - type: mcp-endpoint
          properties: {port: 8080, description: "Kubernetes docs search"}
    - name: sre
      type: agent
      dependsOn: [kagent-default, gpt, k8s-docs]
      properties:
        model: {name: gpt}
        systemPrompt: You help SREs on team A.
        mcpServers: [{name: k8s-docs}]
      traits:
        - type: egress
          properties:
            destinations: [{origin: https://api.github.com, header: Authorization, prefix: "Bearer ", secret: {name: gh, key: token}}]
```

## Rules for every definition

- CUE 0.14, closed `parameter`, `+usage` on every field, defaults copied from the CRD.
- `labels: "definition.oam.dev/provides"`: `ai-agent`, `ai-agent-template`, `ai-model`, `mcp-server`, `ai-agent-runtime`, `egress`, `mcp-endpoint`.
- `workload: type: "autodetects.core.oam.dev"` on components, as today, because the module applies definitions before the chart installs the CRDs.
- Health expressions guard every `status` read (`*x | default`), so a new object is unhealthy rather than incomplete.
- Secrets only by reference, in every definition.
- Render tests under `tests/` (`vela def test`), outside `definitions/`, as in #852: defaults, each CEL rule written into CUE, and an invalid input per definition.

## Decisions

1. **Where agents run:** in any namespace, each with its own `harness` and WorkerPool. Whether Substrate's snapshot store accepts a WorkerPool outside `kagent` with no further setup is still unchecked.
2. **`harness` references its WorkerPool** (`workerPool`, required). The WorkerPool comes from agent-substrate's `workerpool` component.
3. **Models:** each Application brings a `model`; nothing shared is created at install.
4. **`agent` replaced in v1.** The pass-through had never been installed. Module version 0.4.0.

## Checks before implementing

- `appliesToWorkloads`: vela-core only stores it with the schema (`pkg/controller/utils/capability.go`) and never checks it when rendering, so the traits attach whatever the workload type. It documents intent.
- A WorkerPool and Harness outside the `kagent` namespace on the scratch cluster: worker pods start, snapshots write to `snapshotLocation`.
- The kagent controller's `watchNamespaces` default (`[]`, all) stays as is in the module values.
