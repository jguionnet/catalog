# agent-substrate (crate)

[Agent Substrate](https://github.com/agent-substrate/substrate) as a KubeVela 1.12 crate (needs 1.12.0-alpha.4 or later). This replaces the `experimental/addons/agent-substrate` addon, which targets 1.11-style addons.

Needs KubeVela 1.12.0-alpha.4 or later with `featureGates.enableCrateComponent=true`, and Kubernetes 1.35 or later with the `ClusterTrustBundle`, `ClusterTrustBundleProjection` and `PodCertificateRequest` feature gates.

## Layout

| Path | Installs |
| --- | --- |
| `auxiliary/namespaces.yaml` | `ate-system` and `podcertificate-controller-system`. Its own tier, because KubeVela dry-runs every object of a tier before applying any. |
| `v1/auxiliary/10-base.yaml` | RBAC and the script and SQL ConfigMaps for the bootstrap and database setup Jobs, and the `atenet-client` ServiceAccount: `kubectl ate proxy` requests a client certificate for it, and `atenet-router` admits its SPIFFE ID (since 0.2.0). |
| `v1/auxiliary/00-application.yaml` | The `agent-substrate` Application in `vela-system`: key bootstrap Job, the four Helm charts, shared Postgres, database setup Job and its NetworkPolicy, ordered with `dependsOn`. |
| `v1/definitions/workerpool.cue` | `agent-substrate/v1/workerpool`, a Substrate `WorkerPool` (see below). |

A crate tier only applies objects and reports healthy once they are accepted. The nested Application is what keeps the waiting and ordering the addon had (Helm `wait`, `dependsOn`).

## The workerpool component

Writes one `ate.dev/v1` WorkerPool, with parameters checked against the substrate 1.0.0 CRD. Agents can only use a pool in their own namespace, so every namespace with agents needs one.

| Parameter | Default | Becomes |
| --- | --- | --- |
| `replicas` | `1` | `spec.replicas` |
| `sandboxClass` | `gvisor` (or `microvm`) | the one `spec.sandboxClasses` entry; cannot change after creation |
| `sandboxConfig` | unset: the class's default SandboxConfig | `configRef.name` |
| `workerImage` | `ghcr.io/kagent-dev/substrate/ateworker-<sandboxClass>:v1.0.0` | `spec.workerImage` |
| `podLabels`, `podAnnotations`, `resources`, `nodeSelector`, `tolerations`, `nodeAffinity`, `priorityClassName` | unset | `spec.template` |
| `serviceAccount` | unset: Substrate creates and uses `ateworker` | `spec.template.serviceAccountName` (must exist) |

`vela dry-run` refuses a pool name over 63 characters, a `workerImage` built for the other sandbox class (`ateworker-microvm` with `gvisor`), and pod label or annotation keys in `ate.dev`. Healthy once the sandbox class resolved to a SandboxConfig (condition `Resolved`) and `readyReplicas` reached `replicas`; the status message says which.

`podLabels` go on the worker pods. The WorkerPool's own labels (`metadata.labels`, set with a trait) are the ones Substrate copies to the registered workers, and the ones schedulers select by. For kagent, the kagent crate's `worker` trait sets them.

### Tests

```shell
uv run --no-project --with pyyaml python3 tests/run_tests.py [filter]
```

Render cases in `tests/render/`, health cases in `tests/health/`, run by the runner shared with the kagent crate ([`../tests/definition_tests.py`](../tests/definition_tests.py)). They prove the template and its checks; the CRD's admission rules and the controller are not exercised.

## Install

```shell
vela crate registry add crates <oci-registry-url>
vela crate publish ./agent-substrate --registry crates
vela crate deploy agent-substrate --registry crates
```

## Differences from the addon

- No parameters. The crate declares none, so the addon defaults are fixed in `00-application.yaml` (chart repo `oci://ghcr.io/kagent-dev/substrate/helm`, version `1.0.0`, the kagent controller as owner and database client). Edit the file and bump `version` in `_crate.cue` to change them.
- Disabling removes the namespaces and with them the database and generated keys, as the addon did.

## Limitations

- **Snapshot-store credentials are not rotated.** Since 0.3.0 the bootstrap Job generates random keys into `kagent-rustfs-credentials` (read by the atelet chart) and copies them into `substrate-rustfs-values`, which the `substrate` chart reads through `valuesFrom`. An install upgraded from 0.2.0 keeps its existing keys, the chart defaults (`rustfsadmin`). To rotate (not tested), delete both Secrets and the `substrate-bootstrap-2` Job, let the Application recreate the Job, then restart the atelet pods.
- The certificate authorities expire after 365 days and nothing rotates them.
- The database setup runs `psql` through `kubectl exec` from a Job, so a Role in `ate-system` grants `pods/exec`. Since 0.3.0 Postgres is a StatefulSet and the Role names its one pod, `kagent-postgresql-0`. The Role stays after setup.
- A Job's pod template cannot change, so a Job is renamed when its scripts or command change (`substrate-bootstrap-2`, `postgres-setup-2`). The upgrade then runs the new Job and removes the old one.
- The Jobs are plain objects, so later steps wait through Helm's `wait`, not on Job completion.
- No install parameters: settings are fixed text (see [Crates vs addons](../README.md)).

## Not verified

`vela crate deploy --dry-run` renders with vela 1.12.0-alpha.4. It has not been installed on a cluster. The `workerpool` definition passes its render and health tests and `vela def vet`; it has not been applied to a cluster.
