// A Substrate WorkerPool (ate.dev/v1 in chart 1.0.0: replicas, sandboxClasses and
// workerImage are required). The spec is passed through as written, so it follows
// whichever Substrate chart version the module installed.
"workerpool": {
	type:        "component"
	description: "Creates a Substrate WorkerPool (ate.dev) in the application namespace."
	// Autodetect: the CRD comes from a chart installed after the definitions, and
	// a fixed workload type is rejected at admission until the CRD exists.
	attributes: workload: type: "autodetects.core.oam.dev"
}

template: {
	output: {
		apiVersion: "ate.dev/v1"
		kind:       "WorkerPool"
		metadata: name: context.name
		spec: parameter.spec
	}
	parameter: {
		// +usage=The WorkerPool spec, as the installed Substrate version defines it.
		spec: {...}
	}
}
