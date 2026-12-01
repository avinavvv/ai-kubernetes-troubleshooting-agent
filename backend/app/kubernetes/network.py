"""Network Inspector: services that route to nothing, and cluster DNS health."""

import re
from collections import Counter, defaultdict
from typing import Any

from app.kubernetes.kubectl import KubectlExecutor
from app.kubernetes.utils import format_selector, labels_match, namespace_args

DNS_ERROR_PATTERN = re.compile(
    r"no such host|name resolution|could not resolve|ENOTFOUND|getaddrinfo|NXDOMAIN|bad address", re.I)
MAX_LABEL_HINTS = 5
# Labels added by controllers; they never appear in a service selector and just add noise.
GENERATED_LABELS = {"pod-template-hash", "controller-revision-hash", "statefulset.kubernetes.io/pod-name"}


def fetch_services(executor: KubectlExecutor, namespace: str | None = None) -> list[dict[str, Any]]:
    """kubectl get svc -A -o json"""
    return executor.run_json(["get", "services", *namespace_args(namespace)]).get("items", [])


def fetch_endpoint_slices(executor: KubectlExecutor, namespace: str | None = None) -> list[dict[str, Any]]:
    """kubectl get endpointslices -A -o json (the replacement for the deprecated Endpoints API)"""
    return executor.run_json(["get", "endpointslices", *namespace_args(namespace)]).get("items", [])


def fetch_dns_pods(executor: KubectlExecutor) -> list[dict[str, Any]]:
    """CoreDNS pods: kubectl get pods -n kube-system -l k8s-app=kube-dns -o json"""
    return executor.run_json(["get", "pods", "-n", "kube-system", "-l", "k8s-app=kube-dns"]).get("items", [])


def _ready_endpoint_counts(slices: list[dict[str, Any]]) -> Counter:
    counts: Counter = Counter()
    for endpoint_slice in slices:
        meta = endpoint_slice.get("metadata", {})
        service = meta.get("labels", {}).get("kubernetes.io/service-name")
        if not service:
            continue
        for endpoint in endpoint_slice.get("endpoints") or []:
            # Per the API, a missing "ready" means ready.
            if (endpoint.get("conditions") or {}).get("ready", True):
                counts[(meta.get("namespace"), service)] += 1
    return counts


def _declared_ports(pods: list[dict[str, Any]]) -> set:
    ports: set = set()
    for pod in pods:
        for container in pod.get("spec", {}).get("containers", []):
            for port in container.get("ports", []) or []:
                ports.add(port.get("containerPort"))
                if port.get("name"):
                    ports.add(port["name"])
    return ports


def analyze_services(
    services: list[dict[str, Any]], slices: list[dict[str, Any]], pods: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    live_pods = defaultdict(list)
    for pod in pods:
        if pod.get("status", {}).get("phase") not in {"Succeeded", "Failed"}:
            live_pods[pod.get("metadata", {}).get("namespace")].append(pod)
    ready_counts = _ready_endpoint_counts(slices)

    findings = []
    for service in services:
        meta, spec = service.get("metadata", {}), service.get("spec", {})
        selector = spec.get("selector") or {}
        if spec.get("type") == "ExternalName" or not selector:
            continue  # no selector = endpoints are managed by hand; nothing to check

        namespace, name = meta.get("namespace"), meta.get("name")
        namespace_pods = live_pods[namespace]
        matching = [p for p in namespace_pods if labels_match(selector, p.get("metadata", {}).get("labels"))]
        ready = ready_counts[(namespace, name)]
        issues: list[dict[str, Any]] = []

        if not matching:
            label_sets = {
                format_selector({k: v for k, v in (p.get("metadata", {}).get("labels") or {}).items()
                                 if k not in GENERATED_LABELS})
                for p in namespace_pods
            }
            issues.append({
                "type": "selector_mismatch",
                "message": f"selector {format_selector(selector)} matches no pods in namespace {namespace}",
                "pod_labels_in_namespace": sorted(label_sets)[:MAX_LABEL_HINTS],
            })
        else:
            if ready == 0:
                issues.append({
                    "type": "no_ready_endpoints",
                    "message": f"{len(matching)} pod(s) match the selector but none are ready to receive traffic",
                })
            declared = _declared_ports(matching)
            if declared:
                for port in spec.get("ports", []):
                    target = port.get("targetPort", port.get("port"))
                    if target not in declared:
                        issues.append({
                            "type": "possible_port_mismatch",
                            "message": f"targetPort {target} is not a port declared by the matching pods "
                                       f"({', '.join(map(str, sorted(declared, key=str)))})",
                        })

        if issues:
            findings.append({
                "name": name, "namespace": namespace, "type": spec.get("type", "ClusterIP"),
                "selector": selector, "matching_pods": len(matching), "ready_endpoints": ready, "issues": issues,
            })
    return findings


def analyze_dns(dns_pods: list[dict[str, Any]], logs_section: dict[str, Any] | None = None) -> dict[str, Any]:
    ready = sum(
        1 for pod in dns_pods
        if any(c.get("type") == "Ready" and c.get("status") == "True" for c in pod.get("status", {}).get("conditions", []))
    )
    issues = []
    if not dns_pods:
        issues.append("no CoreDNS pods found in kube-system (label k8s-app=kube-dns)")
    elif ready < len(dns_pods):
        issues.append(f"{len(dns_pods) - ready}/{len(dns_pods)} CoreDNS pods are not ready")

    # Name-resolution errors in app logs are a DNS clue even when CoreDNS looks healthy.
    log_hints = []
    for entry in (logs_section or {}).get("collected", []):
        for item in entry.get("relevant_lines", []):
            if DNS_ERROR_PATTERN.search(item["line"]):
                log_hints.append({"pod": entry["name"], "namespace": entry["namespace"], "line": item["line"]})
    if log_hints:
        issues.append(f"{len(log_hints)} log line(s) show name-resolution failures")

    return {
        "healthy": not issues,
        "coredns_pods": len(dns_pods),
        "coredns_ready": ready,
        "issues": issues,
        "log_hints": log_hints[:10],
    }


def inspect_network(
    executor: KubectlExecutor, pods: list[dict[str, Any]], namespace: str | None = None,
    logs_section: dict[str, Any] | None = None,
) -> dict[str, Any]:
    services = fetch_services(executor, namespace)
    service_issues = analyze_services(services, fetch_endpoint_slices(executor, namespace), pods)
    dns = analyze_dns(fetch_dns_pods(executor), logs_section)
    return {
        "healthy": not service_issues and dns["healthy"],
        "total_services": len(services),
        "service_issues": service_issues,
        "dns": dns,
    }
