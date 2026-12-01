#!/usr/bin/env python3
"""Break a local cluster on purpose and check that the agent finds the cause.

For each scenario: apply it, wait until Kubernetes shows the failure, run the agent
(evidence + AI) inside the backend container, check the answer, then delete the namespace.

Usage (the app must be running with docker compose):
    python3 scripts/test_scenarios.py                 # all scenarios, with AI
    python3 scripts/test_scenarios.py oom selector    # only some
    python3 scripts/test_scenarios.py --no-ai         # evidence only (no LLM calls)
    python3 scripts/test_scenarios.py --keep          # leave the namespaces for the dashboard
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "ai-k8s-agent-backend"

# key -> (file, namespace, pod state to wait for, word groups the diagnosis must mention)
SCENARIOS = {
    "crashloop": ("1-crashloop.yaml", "k8s-agent-test-crashloop", "CrashLoopBackOff",
                  [["database_url"], ["secret", "configmap"]]),
    "imagepull": ("2-imagepull.yaml", "k8s-agent-test-imagepull", "ImagePullBackOff",
                  [["image", "tag"], ["set image", "update", "correct", "valid"]]),
    "oom": ("3-oomkilled.yaml", "k8s-agent-test-oom", "OOMKilled",
            [["memory"], ["limit"], ["increase", "raise", "set resources"]]),
    "selector": ("4-selector-mismatch.yaml", "k8s-agent-test-selector", "selector_mismatch",
                 [["selector"], ["label"], ["patch", "update", "change"]]),
    "healthy": ("5-healthy.yaml", "k8s-agent-test-healthy", None, []),
}

# Runs inside the backend container: same code path as the API, without needing a user login.
AGENT = """
import json, sys
from app.ai.agent import diagnose
from app.ai.llm_client import LLMError
from app.kubernetes.clusters import executor_for
from app.services.investigation_service import run_investigation
context, namespace, use_ai = sys.argv[1], sys.argv[2], sys.argv[3] == "yes"
evidence = run_investigation(namespace, executor=executor_for(context))
out = {"evidence": evidence, "diagnosis": None, "error": None, "error_kind": None}
if use_ai:
    try:
        out["diagnosis"] = diagnose(evidence).model_dump()
    except LLMError as exc:
        out["error"], out["error_kind"] = str(exc), exc.kind
print("RESULT:" + json.dumps(out))
"""


def sh(*args: str, check: bool = True) -> str:
    done = subprocess.run(args, capture_output=True, text=True)
    if check and done.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(args)}\n{done.stderr.strip()}")
    return done.stdout


def wait_for(context: str, namespace: str, state: str | None, timeout: int = 180) -> bool:
    """Wait until the failure is visible (or, for the healthy case, until the pod is ready)."""
    kubectl = ["kubectl", "--context", context, "-n", namespace]
    deadline = time.time() + timeout
    while time.time() < deadline:
        pods = json.loads(sh(*kubectl, "get", "pods", "-o", "json") or '{"items": []}').get("items", [])
        statuses = [c for p in pods for c in p.get("status", {}).get("containerStatuses", [])]
        if state is None and statuses and all(c.get("ready") for c in statuses):
            return True
        if state == "selector_mismatch" and statuses and all(c.get("ready") for c in statuses):
            return True
        for c in statuses:
            waiting = (c.get("state", {}).get("waiting") or {}).get("reason")
            last = (c.get("lastState", {}).get("terminated") or {}).get("reason")
            ended = (c.get("state", {}).get("terminated") or {}).get("reason")
            if state == "OOMKilled" and "OOMKilled" in (last, ended) and c.get("restartCount", 0) >= 1:
                return True
            if state in ("CrashLoopBackOff", "ImagePullBackOff") and waiting == state:
                return True
            # A crashing pod often sits in "terminated: Error" between restarts and never shows the waiting
            # reason CrashLoopBackOff, so a container that keeps failing and restarting counts as the failure.
            if state == "CrashLoopBackOff" and c.get("restartCount", 0) >= 2 and "Error" in (last, ended):
                return True
        time.sleep(3)
    return False


def run_agent(context: str, namespace: str, use_ai: bool) -> dict:
    for attempt in range(1, 4):
        output = sh("docker", "exec", CONTAINER, "python", "-c", AGENT, context, namespace, "yes" if use_ai else "no")
        result = json.loads(next(l for l in output.splitlines() if l.startswith("RESULT:"))[7:])
        if result["error_kind"] not in ("rate_limit", "server", "bad_answer", "timeout") or attempt == 3:
            return result
        print(f"    AI not available ({result['error_kind']}), retrying in 45s...")
        time.sleep(45)
    return result


def evidence_found(key: str, evidence: dict) -> bool:
    summary = evidence["summary"]
    if key == "healthy":
        return summary["problematic_pods"] == 0 and summary["service_issues"] == 0
    if key == "selector":
        return any(i["type"] == "selector_mismatch" for s in evidence["network"]["service_issues"] for i in s["issues"])
    wanted = SCENARIOS[key][2]
    pods = evidence["pods"]["problematic_pods"]
    if key == "crashloop":  # between restarts the same pod shows "Error" instead of "CrashLoopBackOff"
        return any(p["status"] in ("CrashLoopBackOff", "Error") and p["restarts"] >= 1 for p in pods)
    return any(wanted in (p["status"], p.get("last_termination_reason")) for p in pods)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenarios", nargs="*", help=f"any of: {', '.join(SCENARIOS)} (default: all)")
    parser.add_argument("--context", default="kind-kubernetes-demo-cluster")
    parser.add_argument("--no-ai", action="store_true", help="only check the collected evidence")
    parser.add_argument("--keep", action="store_true", help="do not delete the test namespaces")
    parser.add_argument("--allow-non-local", action="store_true", help="allow a context that is not kind/minikube")
    args = parser.parse_args()

    unknown = set(args.scenarios) - set(SCENARIOS)
    if unknown:
        parser.error(f"unknown scenario: {', '.join(sorted(unknown))}")
    # These scenarios create broken workloads: never do that on a real cluster by accident.
    if not (args.context.startswith("kind-") or args.context == "minikube") and not args.allow_non_local:
        parser.error(f"'{args.context}' is not a local cluster. Use --allow-non-local if you really mean it.")

    results = {}
    kubectl = ["kubectl", "--context", args.context]
    for key in args.scenarios or list(SCENARIOS):
        filename, namespace, state, expected = SCENARIOS[key]
        print(f"\n=== {key}  ({namespace} on {args.context})")
        # A namespace from an earlier run may still be terminating.
        sh(*kubectl, "delete", "namespace", namespace, "--ignore-not-found", "--timeout=120s")
        sh(*kubectl, "apply", "-f", str(ROOT / "examples/scenarios" / filename))
        try:
            if not wait_for(args.context, namespace, state):
                print("    FAIL: the failure did not appear in time")
                results[key] = False
                continue
            result = run_agent(args.context, namespace, not args.no_ai)
            ok = evidence_found(key, result["evidence"])
            print(f"    evidence: {'found' if ok else 'MISSING'}  {result['evidence']['summary']}")
            if not args.no_ai:
                diagnosis = result["diagnosis"]
                if diagnosis is None:
                    print(f"    FAIL: no diagnosis ({result['error']})")
                    ok = False
                elif key == "healthy":
                    print(f"    AI: healthy={diagnosis['healthy']}  \"{diagnosis['summary']}\"")
                    ok = ok and diagnosis["healthy"]
                else:
                    issues = diagnosis["issues"]
                    text = json.dumps(issues).lower()
                    missing = [group for group in expected if not any(word in text for word in group)]
                    top = issues[0] if issues else {}
                    print(f"    root cause: {top.get('root_cause')}")
                    print(f"    fix:        {top.get('fix')}")
                    for command in top.get("kubectl_commands", [])[:3]:
                        print(f"      $ {command}")
                    print(f"    confidence: {top.get('confidence')}%")
                    if missing:
                        print(f"    answer does not mention: {missing}")
                    ok = ok and bool(issues) and not missing
            print(f"    {'PASS' if ok else 'FAIL'}")
            results[key] = ok
        finally:
            if not args.keep:
                sh(*kubectl, "delete", "namespace", namespace, "--wait=false", check=False)

    print("\n" + "\n".join(f"{'PASS' if ok else 'FAIL'}  {key}" for key, ok in results.items()))
    return 0 if results and all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
