"""Render and health tests for the kagent module's definitions.

Render: tests/render/<case>/app.yaml goes through `vela dry-run --offline` with every
definition in v1/definitions. expected.yaml lists objects the output has to contain
(each expected key and value present; lists compared item by item). A case with
error.txt instead has to fail, and the error has to contain each of its lines.

Health: tests/health/<case>.yaml names a definition, gives context.output (and
context.outputs for traits), and the expected isHealth. The definition's healthPolicy
is rendered with `vela def render` and evaluated with cue.

Run: uv run --no-project --with pyyaml python3 tests/run_tests.py [filter]
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DEFS = os.path.join(HERE, "..", "v1", "definitions")
ENV = {**os.environ, "KUBECONFIG": "/dev/null"}


def contains(actual, expected, path="$"):
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f"{path}: want a map, got {actual!r}"
        for key, value in expected.items():
            if key not in actual:
                return f"{path}.{key}: missing"
            problem = contains(actual[key], value, f"{path}.{key}")
            if problem:
                return problem
        return None
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return f"{path}: want {expected!r}, got {actual!r}"
        for i, (a, e) in enumerate(zip(actual, expected)):
            problem = contains(a, e, f"{path}[{i}]")
            if problem:
                return problem
        return None
    if actual != expected:
        return f"{path}: want {expected!r}, got {actual!r}"
    return None


def absent(actual, keys):
    """keys: dotted paths that must not be present in the object."""
    for dotted in keys:
        node = actual
        found = True
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                found = False
                break
        if found:
            return f"{dotted}: should be absent, is {node!r}"
    return None


def find(objects, want):
    for obj in objects:
        if obj.get("kind") == want.get("kind") and obj.get("metadata", {}).get("name") == want.get("metadata", {}).get("name"):
            return obj
    return None


def definitions_dir(tmp):
    """The module's definitions plus the built-ins under fixtures/, in one directory."""
    for src in (DEFS, os.path.join(HERE, "fixtures", "definitions")):
        for name in os.listdir(src):
            shutil.copy(os.path.join(src, name), tmp)
    return tmp


def run_render(case_dir):
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            ["vela", "dry-run", "--offline", "-d", definitions_dir(tmp), "-f", os.path.join(case_dir, "app.yaml")],
            capture_output=True, text=True, env=ENV,
        )
    error_file = os.path.join(case_dir, "error.txt")
    if os.path.exists(error_file):
        if proc.returncode == 0:
            return "rendered, but an error was expected"
        out = proc.stdout + proc.stderr
        for line in open(error_file).read().splitlines():
            if line.strip() and line.strip() not in out:
                return f"error does not mention {line.strip()!r}:\n{out[-600:]}"
        return None
    if proc.returncode != 0:
        return f"dry-run failed:\n{(proc.stdout + proc.stderr)[-2000:]}"
    objects = [d for d in yaml.safe_load_all(proc.stdout) if d]
    expected = yaml.safe_load(open(os.path.join(case_dir, "expected.yaml")))
    for want in expected.get("objects", []):
        mustnt = want.pop("_absent", [])
        got = find(objects, want)
        if got is None:
            names = [(o.get("kind"), o.get("metadata", {}).get("name")) for o in objects]
            return f"no {want.get('kind')}/{want.get('metadata', {}).get('name')} in {names}"
        problem = contains(got, want) or absent(got, mustnt)
        if problem:
            return f"{want['kind']}/{want['metadata']['name']}: {problem}"
    if "count" in expected and len(objects) != expected["count"]:
        return f"want {expected['count']} objects, got {len(objects)}"
    return None


def health_policy(definition):
    proc = subprocess.run(["vela", "def", "render", os.path.join(DEFS, definition)],
                          capture_output=True, text=True, env=ENV)
    if proc.returncode != 0 or "apiVersion:" not in proc.stdout:
        raise ValueError(f"vela def render {definition} failed: {(proc.stdout + proc.stderr)[-400:]}")
    # Log lines come first on stdout; the definition starts at apiVersion.
    text = proc.stdout[proc.stdout.index("apiVersion:"):]
    status = yaml.safe_load(text)["spec"].get("status", {})
    return status.get("healthPolicy", "")


def run_health(case_file):
    case = yaml.safe_load(open(case_file))
    try:
        policy = health_policy(case["definition"])
    except ValueError as e:
        return str(e)
    context = {"output": case.get("output", {}), "outputs": case.get("outputs", {})}
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "policy.cue"), "w") as f:
            f.write(policy + "\ncontext: " + json.dumps(context) + "\n")
            f.write("parameter: " + json.dumps(case.get("parameter", {})) + "\n")
        proc = subprocess.run(["cue", "export", "-e", "isHealth", os.path.join(tmp, "policy.cue")],
                              capture_output=True, text=True)
    if proc.returncode != 0:
        return f"cue: {proc.stderr.strip()}"
    got = json.loads(proc.stdout)
    if got != case["want"]:
        return f"isHealth: want {case['want']}, got {got}"
    return None


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    failures = 0
    total = 0
    render_root = os.path.join(HERE, "render")
    for name in sorted(os.listdir(render_root)) if os.path.isdir(render_root) else []:
        if only not in f"render/{name}":
            continue
        total += 1
        problem = run_render(os.path.join(render_root, name))
        print(("FAIL" if problem else "ok  "), f"render/{name}", f"\n     {problem}" if problem else "")
        failures += bool(problem)
    health_root = os.path.join(HERE, "health")
    for name in sorted(os.listdir(health_root)) if os.path.isdir(health_root) else []:
        if only not in f"health/{name}":
            continue
        total += 1
        problem = run_health(os.path.join(health_root, name))
        print(("FAIL" if problem else "ok  "), f"health/{name}", f"\n     {problem}" if problem else "")
        failures += bool(problem)
    print(f"{total - failures}/{total} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
