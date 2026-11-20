# Modules vs addons

Notes from moving `agent-substrate` and `kagent` from 1.11-style addons (`experimental/addons/`) to KubeVela 1.12 modules (this folder).

## What changes

| | Addon (1.11) | Module (1.12) |
| --- | --- | --- |
| Source | `metadata.yaml`, `parameter.cue`, `template.cue`, `resources/` | `_module.cue`, `auxiliary/`, `vN/_version.cue`, `vN/auxiliary/`, `vN/definitions/` |
| Install parameters | Yes (`parameter.cue`, `vela addon enable -s key=value`) | **None** |
| What it installs | One Application built from `template.cue` and `resources/` | Plain K8s objects in tiers, then definitions |
| Ordering and waiting | `dependsOn` between components, Helm `wait` | Tiers apply in order and report healthy once applied; nothing waits for readiness |
| Helm releases | `helmchart` components | No home in a tier; put them in a nested `Application` object |
| Definitions | Optional | At least one per line |
| Distribution | Addon registry | OCI registry (`vela module publish`) |
| Install | `vela addon enable` | `vela module deploy`, needs `featureGates.enableModuleComponent=true` |
| Versioning | Addon semver | Module semver plus API lines (`v1`, `v1beta1`) |

## No install parameters

**Modules take no install parameters, so moving the two addons over hard-codes the chart versions, database clients and other settings.** The values the addons exposed in `parameter.cue` are now fixed in each module's `v1/auxiliary/00-application.yaml`:

| Module | Fixed values |
| --- | --- |
| `agent-substrate` | chart repo `oci://ghcr.io/kagent-dev/substrate/helm`, chart version `1.0.0`, bootstrap owners, ingress SPIFFE IDs, credential namespaces, database clients, the openssl and kubectl images |
| `kagent` | chart repo and version `1.0.1`, provider `openAI`, model `gpt-5-mini`, Secret name `kagent-provider-values`, worker image, kubectl image |

To change one, edit the file, bump `version` in `_module.cue` (a published version is immutable) and publish again. Other ways to get per-install settings:

- **Definitions carry parameters.** A component definition in `vN/definitions/` has a normal `parameter` block, so anything per-instance belongs in an Application that uses the module's components (as `workerpool` and `agent` do).
- **One module per variant** when the difference is a version or a set of clients, for example `agent-substrate` pinned to different chart versions on different lines (`v1`, `v2`).
- **Keep the addon** where install-time parameters matter more than versioned APIs. KEP-2.13 keeps addons and `definitions/` as a supported path, not a migration target.

## Module versions lose their install settings

- The 1.11 addons let you set `chartVersion`, `bootstrapOwners`, `databaseClients`, `credentialNamespaces` and the image names at enable time.
- A 1.12 module is a fixed folder of objects and definitions. The module itself has no place to pass in settings.
- Each addon was exported with its defaults filled in, and the result written into the module's files. The values are now fixed text in those files.
- To use a different chart version or another set of database clients, edit the module's files and publish a new version. Alternatively, a module definition could take the values as its own parameters.

**Decision needed:** which of these settings do people really need to change, and should those move into a definition's parameters? Until that is decided, everything is fixed text. A candidate split:

| Setting | Likely to change? | Where it could live |
| --- | --- | --- |
| `chartVersion` | Yes, on every upgrade | New module version, or a new API line |
| `bootstrapOwners`, `ingressAllowedSPIFFEIDs`, `credentialNamespaces`, `databaseClients` | Per install | Definition parameters, or one module per variant |
| `defaultProvider`, `openAIModel` | Per install | Definition parameters, or the `kagent-provider-values` Secret |
| `opensslImage`, `kubectlImage`, `workerImage` | Rarely (mirrors, air-gapped) | Fixed text; edit and republish |

A definition's parameters only reach objects that definition renders. The Helm releases in the nested Application are not rendered by a definition, so moving a setting there means redesigning how that release is installed.

## A running module does not mean Substrate works

- A module installs its files in tiers, and each tier counts as done once Kubernetes **accepts** the objects. It does not wait for them to start working.
- The real install (the Helm charts, Postgres and the setup Jobs) sits inside one nested Application object. For the module, creating that object is enough to count as done.
- So the module Applications (`module-<name>`, `module-<name>-deploy`) can reach `running` while a chart such as `substrate-crds` is failing inside the nested Application.
- Deploying `kagent` right after `agent-substrate` reports `running` can start it before Substrate's database is ready.
- **Check the nested Applications**, not only the module ones: `kubectl -n vela-system get applications` and look at `agent-substrate` and `kagent`. `create-kind-cluster1.12.sh` waits on both, and on `agent-substrate` before it deploys `kagent`.

An addon has no such gap. `vela addon enable` installs one Application whose components are the charts and Jobs, so its health is the install's health.

## Nesting an Application in a module: keep it first in its tier

The Helm releases live in an Application nested in the module, and that Application has to be the first object of its tier. Otherwise its Helm steps fail.

**Symptom.** The nested `agent-substrate` Application fails at its first chart, while the module Applications look fine:

```text
substrate-crds: apply.$returns.outputs."objects-11".apiVersion: conflicting values "v1" and "apiextensions.k8s.io/v1"
```

**Cause.**

1. A tier is one `k8s-objects` component. Its first object is the component's workload; every later object is an output, and KubeVela stamps it with `trait.oam.dev/resource: objects-N` and `trait.oam.dev/type: AuxiliaryWorkload`. The module also stamps its own bookkeeping (`app.oam.dev/name: module-agent-substrate`, `app.oam.dev/last-applied-configuration` and so on).
2. With `20-application.yaml` sorting after `10-base.yaml`, the nested Application was the 12th object, so it got `trait.oam.dev/resource: objects-11`.
3. An Application passes its own labels down to everything it renders. Every object the `helmchart` component produced (the release ConfigMap and the CRDs) now carried `objects-11`, and KubeVela keys component outputs by that label. Two different objects claimed one key, and CUE refused to unify them.

**What did not work: `filter.oam.dev/label-keys`.** An Application can list label keys not to pass down with `filter.oam.dev/label-keys` (and `filter.oam.dev/annotation-keys`). Annotating the live Application by hand fixed it, but shipping the annotations in the module file did not. vela-core strips the `filter.oam.dev/*` annotations from every object an Application renders (`DefaultFilterAnnots` in `apis/types/types.go`), so the outer tier removed them before the nested Application was created. A hand test on a live cluster can pass while the same annotations in a module file never arrive.

**Fix.** The file is `v1/auxiliary/00-application.yaml`, so it sorts first and is the tier's workload. A workload gets no `trait.*` labels, so nothing collides. The remaining inherited labels (`app.oam.dev/resourceType: WORKLOAD`, `app.oam.dev/component` and so on) are harmless.

**Verified** on a kind cluster with vela-core 1.12.0-alpha.1. After removing only the two `trait.*` labels from the nested Application and forcing a new revision, all eight `agent-substrate` steps succeeded and every pod in `ate-system` ran. Rendering both modules with the 1.12 module parser puts the Application at `objects[0]` of its tier.

**Rules for nesting an Application in a module:**

- One nested Application per tier, in the file that sorts first (`00-`).
- Don't rely on `filter.oam.dev/*` annotations on objects a module installs; they are stripped.
- A changed label only takes effect on a new revision: an annotation change alone does not re-render, and `vela workflow restart` reuses the old revision. Bump `app.oam.dev/publishVersion` when testing by hand.
- To check a cluster, look at the labels the chart left: `kubectl -n ate-system get cm substrate-crds-helm-release -o jsonpath='{.metadata.labels.trait\.oam\.dev/resource}'` should print nothing.

An addon never hits this: `vela addon enable` installs the charts as components of one Application, with nothing in between.

## Other things we hit

- **No waiting inside a tier.** The nested Application keeps what the addon had: `dependsOn`, Helm `wait`, Jobs.
- **A nested Application must be the first object in its tier.** See [above](#nesting-an-application-in-a-module-keep-it-first-in-its-tier).
- **Definitions are applied before the charts' CRDs exist.** A definition that names its workload kind (`attributes.workload.definition`) is rejected at admission until the CRD is there. Since the definitions tier never waits for the Helm releases, the definitions use `autodetects.core.oam.dev`.
- **Namespaces are their own tier.** A tier dry-runs every object before applying any, so a namespace and objects in it cannot share a tier. Module-level `auxiliary/` is tier 1, `vN/auxiliary/` is tier 2.
- **Objects without a namespace get `vela-system`.** Cluster-scoped objects are fine, since the API server drops it.
- **Module order is manual.** Nothing declares that `kagent` needs `agent-substrate`; deploy them in that order.
- **Disabling still deletes data.** The namespaces are module-owned, so removing the module removes the database and generated keys, as the addon did.
- **A line cannot be empty.** It needs at least one definition, so each module ships a pass-through one (`workerpool`, `agent`).

## Try it

`substrate-kind-spike/create-kind-cluster1.12.sh` in the `kubecon-na-2026` repo recreates the `substrate` kind cluster, installs KubeVela 1.12 with the module gate, and publishes and deploys both modules through a local registry.
