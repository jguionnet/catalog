# agent-substrate

Installs [Agent Substrate](https://github.com/agent-substrate/substrate), a Kubernetes-native runtime that runs many stateful AI agents ("actors") on a pool of shared workers. Everything is declarative: there is no installer step to run.

This is an experimental addon. It needs KubeVela v1.12.0-alpha.1 or later and Kubernetes 1.35 or later with the `ClusterTrustBundle`, `ClusterTrustBundleProjection` and `PodCertificateRequest` feature gates and `certificates.k8s.io/v1beta1` enabled.

## What it installs

In dependency order:

1. Namespaces `ate-system` and `podcertificate-controller-system`.
2. A bootstrap Job that creates the certificate authorities and signing keys. It only creates Secrets that are missing, so reruns and upgrades keep the existing keys.
3. The `substrate-crds`, `substrate-podcert`, `substrate-atelet` and `substrate` Helm charts from `oci://ghcr.io/kagent-dev/substrate/helm`.
4. A shared PostgreSQL in `ate-system` (certificate authentication, 500Mi volume) with Substrate's roles and schema.
5. A NetworkPolicy that lets the API server, and namespaces labelled `ate.dev/database-access=true`, reach the database.

## Enable

```shell
vela addon registry add experimental --type helm --endpoint=https://kubevela.github.io/catalog/experimental/
vela addon enable experimental/agent-substrate
```

## Parameters

| Name | Default | Description |
| --- | --- | --- |
| `chartRepo` | `oci://ghcr.io/kagent-dev/substrate/helm` | Chart repository |
| `chartVersion` | `1.0.0` | Version of the four charts |
| `bootstrapOwners` | kagent controller, `ate-client` | Principals that own the install |
| `ingressAllowedSPIFFEIDs` | kagent controller | Identities allowed to send traffic to actors |
| `credentialNamespaces` | `kagent` | Namespaces the credential provider may read Secrets from |
| `databaseClients` | kagent controller | Database clients, as `namespace/serviceAccount=databaseUser` |
| `opensslImage`, `kubectlImage` | pinned | Images for the bootstrap and database Jobs |

## Disabling deletes the data

`vela addon disable agent-substrate` removes the namespaces this addon created. That deletes the database (actor state and anything kagent stored), the snapshot store, and the generated keys. Enabling again creates new keys. Back up the database first if you need it.

## Limitations

- The certificate authorities expire after 365 days and nothing rotates them.
- The snapshot store uses the chart default credentials (`rustfsadmin`).
- The database setup runs `kubectl exec` into the database pod from a Job.
- The Jobs are plain objects, so later steps wait through Helm's `wait` rather than on Job completion.
