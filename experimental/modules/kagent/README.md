# kagent (module)

[kagent](https://github.com/kagent-dev/kagent) on Agent Substrate, as a KubeVela 1.12 module. This replaces the `experimental/addons/kagent` addon.

Deploy the `agent-substrate` module first: this module's database setup Job and RBAC live in `ate-system` and use its shared Postgres.

## Layout

| Path | Installs |
| --- | --- |
| `auxiliary/namespaces.yaml` | The `kagent` namespace. |
| `v1/auxiliary/10-base.yaml` | RBAC and the SQL ConfigMap for the database setup. |
| `v1/auxiliary/00-application.yaml` | The `kagent` Application: database setup Job, then the `kagent-crds` and `kagent` charts. |
| `v1/definitions/agent.cue` | `kagent/v1/agent`, a pass-through component that creates a kagent `Agent`. |

## Model API key

The chart reads `valuesFrom` the Secret `kagent-provider-values` (key `values.yaml`, optional) in the `kagent` namespace. Create it outside Git, for example with External Secrets. A changed Secret is applied on the next reconcile of the `kagent` Application.

## Install

```shell
vela module deploy agent-substrate --registry modules
vela module deploy kagent --registry modules
```

## Differences from the addon

No parameters. Chart version `1.0.1`, provider `openAI` and model `gpt-5-mini` are fixed in `00-application.yaml`.

## Limitations

- **`pods/exec` for the database setup.** The setup Job runs `psql` inside the Postgres pod through `kubectl exec`, so a Role in `ate-system` grants `pods/exec` (create) to the Job's ServiceAccount. Since 0.3.0 the Role names the one Postgres pod, `kagent-postgresql-0`, so this needs `agent-substrate` 0.3.0 or later (Postgres as a StatefulSet). It stays after setup. A TLS admin client in a one-time Job would avoid it.
- The shared Postgres and snapshot store come from `agent-substrate`, which generates the snapshot store's keys.
- No install parameters: settings are fixed text (see [Modules vs addons](../README.md)).

## Not verified

Parsing, rendering and `vela module publish --dry-run` pass. It has not been installed on a cluster. The `agent` definition defaults `apiVersion` to `api.kagent.dev/v1alpha3`, taken from DeepWiki rather than the 1.0.1 chart, so check it against the installed CRD.
