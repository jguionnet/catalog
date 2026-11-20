package main

// kagent on Agent Substrate. The agent-substrate addon provides the control plane
// and the shared Postgres in ate-system; this addon adds kagent's database
// identities and connection Secrets, then installs the kagent charts. The static
// objects are components in resources/*.cue (a component cannot create a namespace
// and objects in it, so the namespace is its own component).

_helm: {
	_name:     string
	_chart:    string
	_values:   {...}
	_deps:     [...string]
	_valuesFrom: [...{...}] | *[]
	name:      _name
	type:      "helmchart"
	dependsOn: _deps
	properties: {
		chart: {
			source:  "\(parameter.chartRepo)/\(_chart)"
			version: parameter.chartVersion
		}
		release: {
			name:      _name
			namespace: "kagent"
		}
		options: {
			wait:            true
			timeout:         "10m"
			createNamespace: false
		}
		values: _values
		if len(_valuesFrom) > 0 {
			valuesFrom: _valuesFrom
		}
	}
}

output: {
	apiVersion: "core.oam.dev/v1beta1"
	kind:       "Application"
	spec: components: [
		kagentNamespace,
		kagentBase,
		{
			// Creates kagent's roles, users and schema in the shared database. The SQL
			// is idempotent. Plain k8s-objects Job: see agent-substrate for why.
			name: "kagent-db-setup"
			type: "k8s-objects"
			dependsOn: ["kagent-base"]
			properties: objects: [{
				apiVersion: "batch/v1"
				kind:       "Job"
				metadata: {
					name:      "kagent-db-setup"
					namespace: "ate-system"
				}
				spec: {
					backoffLimit: 6
					template: spec: {
						restartPolicy:      "OnFailure"
						serviceAccountName: "kagent-db-setup"
						containers: [{
							name:  "setup"
							image: parameter.kubectlImage
							command: ["sh", "-c", #"""
								set -eu
								kubectl -n ate-system rollout status deployment/kagent-postgresql --timeout=5m
								{ echo 'BEGIN;'; cat /sql/kagent-setup.sql; echo; echo 'COMMIT;'; } | \
								kubectl -n ate-system exec -i deployment/kagent-postgresql -c postgresql -- \
								  psql --no-psqlrc --set=ON_ERROR_STOP=1 --username postgres --dbname kagent \
								  --set=kagent_schema=kagent --set=kagent_owner_role=kagent_owner \
								  --set=kagent_owner_user=kagent_owner_user --set=kagent_owner_password= \
								  --set=kagent_readwrite_role=kagent_readwrite \
								  --set=kagent_readwrite_user=kagent_readwrite_user --set=kagent_readwrite_password=
								"""#]
							volumeMounts: [{name: "sql", mountPath: "/sql"}]
						}]
						volumes: [{name: "sql", configMap: name: "kagent-db-setup-sql"}]
					}
				}
			}]
		},
		_helm & {_name: "kagent-crds", _chart: "kagent-crds", _values: {}, _deps: ["kagent-namespace"]},
		_helm & {
			_name: "kagent", _chart: "kagent", _deps: ["kagent-crds", "kagent-db-setup"]
			_values: {
				config: {
					server: grpcReflection: true
					substrate: {
						apiEndpoint: "dns:///api.ate-system.svc:443"
						routerUrl:   "https://atenet-router.ate-system.svc:443"
					}
				}
				controller: substrateClientCertificate: enabled: true
				database: postgres: clientCertificate: enabled: true
				harnesses: enabled: true
				providers: {
					default: parameter.defaultProvider
					openAI: {
						config: apiFormat: "responses"
						model: parameter.openAIModel
					}
				}
				substrateWorkerPool: {
					create:      true
					workerImage: parameter.workerImage
				}
			}
			// The model API key comes from a Secret managed outside Git.
			_valuesFrom: [{kind: "Secret", name: parameter.valuesSecret, namespace: "kagent", key: "values.yaml", optional: true}]
		},
	]
}
