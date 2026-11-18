// A kagent Agent. The spec is passed through as written, so it follows the
// installed kagent chart version.
"agent": {
	type:        "component"
	description: "Creates a kagent Agent in the application namespace."
	attributes: workload: definition: {
		apiVersion: "api.kagent.dev/v1alpha3"
		kind:       "Agent"
	}
}

template: {
	output: {
		apiVersion: parameter.apiVersion
		kind:       "Agent"
		metadata: name: context.name
		spec: parameter.spec
	}
	parameter: {
		// +usage=API version of the Agent CRD in the installed kagent chart.
		apiVersion: *"api.kagent.dev/v1alpha3" | string
		// +usage=The Agent spec, as the installed kagent version defines it.
		spec: {...}
	}
}
