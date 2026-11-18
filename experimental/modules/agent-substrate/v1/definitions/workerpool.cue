// A Substrate WorkerPool. The spec is passed through as written, so it follows
// whichever Substrate chart version the module installed.
"workerpool": {
	type:        "component"
	description: "Creates a Substrate WorkerPool (ate.dev) in the application namespace."
	attributes: workload: definition: {
		apiVersion: "ate.dev/v1alpha1"
		kind:       "WorkerPool"
	}
}

template: {
	output: {
		apiVersion: "ate.dev/v1alpha1"
		kind:       "WorkerPool"
		metadata: name: context.name
		spec: parameter.spec
	}
	parameter: {
		// +usage=The WorkerPool spec, as the installed Substrate version defines it.
		spec: {...}
	}
}
