from app.kubernetes.network import analyze_dns, analyze_services


def svc(name, selector, target_port=80):
    return {"metadata": {"name": name, "namespace": "shop"},
            "spec": {"type": "ClusterIP", "selector": selector, "ports": [{"port": 80, "targetPort": target_port}]}}


def pod(labels, port=80):
    return {"metadata": {"namespace": "shop", "labels": labels}, "status": {"phase": "Running"},
            "spec": {"containers": [{"ports": [{"containerPort": port}]}]}}


def slice_for(service, ready):
    return {"metadata": {"namespace": "shop", "labels": {"kubernetes.io/service-name": service}},
            "endpoints": [{"conditions": {"ready": ready}}]}


def test_selector_mismatch():
    findings = analyze_services([svc("checkout", {"app": "checkout"})], [], [pod({"app": "checkout-v2", "pod-template-hash": "abc"})])
    issue = findings[0]["issues"][0]
    assert issue["type"] == "selector_mismatch"
    assert issue["pod_labels_in_namespace"] == ["app=checkout-v2"]


def test_no_ready_endpoints_and_port_mismatch():
    findings = analyze_services([svc("web", {"app": "web"}, target_port=8080)], [slice_for("web", False)],
                                [pod({"app": "web"})])
    types = [i["type"] for i in findings[0]["issues"]]
    assert types == ["no_ready_endpoints", "possible_port_mismatch"]


def test_healthy_service_and_selectorless_service_are_ignored():
    services = [svc("web", {"app": "web"}), {"metadata": {"name": "kubernetes", "namespace": "default"},
                                             "spec": {"type": "ClusterIP"}}]
    assert analyze_services(services, [slice_for("web", True)], [pod({"app": "web"})]) == []


def test_dns_issues_from_pods_and_logs():
    logs = {"collected": [{"name": "a", "namespace": "shop",
                           "relevant_lines": [{"category": "connection", "line": "dial tcp: lookup db: no such host"}]}]}
    result = analyze_dns([], logs)
    assert result["healthy"] is False
    assert len(result["issues"]) == 2
    assert result["log_hints"][0]["pod"] == "a"
