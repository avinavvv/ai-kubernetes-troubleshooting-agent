from app.kubernetes.events import analyze_events, categorize_event


def event(reason, message, name="web", count=1, last="2026-01-01T10:00:00Z"):
    return {"reason": reason, "message": message, "count": count, "lastTimestamp": last,
            "involvedObject": {"kind": "Pod", "name": name, "namespace": "default"}, "metadata": {}}


def test_categories():
    assert categorize_event(event("Failed", "Error: ErrImagePull")) == "ErrImagePull"
    assert categorize_event(event("Failed", "Failed to pull image \"x\"")) == "FailedPull"
    assert categorize_event(event("FailedMount", "MountVolume.SetUp failed")) == "FailedMount"
    assert categorize_event(event("BackOff", "Back-off restarting failed container")) == "BackOff"
    assert categorize_event(event("Failed", "Error: ImagePullBackOff")) == "ImagePullBackOff"
    assert categorize_event(event("BackOff", "Back-off pulling image \"x\"")) == "ImagePullBackOff"
    assert categorize_event(event("Something", "else")) == "Other"


def test_events_are_grouped_and_counted():
    result = analyze_events([
        event("BackOff", "old", count=3, last="2026-01-01T10:00:00Z"),
        event("BackOff", "new", count=2, last="2026-01-01T11:00:00Z"),
        event("FailedScheduling", "0/1 nodes", name="worker", last="2026-01-01T09:00:00Z"),
    ])
    assert result["summary"] == {"BackOff": 5, "FailedScheduling": 1}
    first = result["findings"][0]
    assert first["count"] == 5 and first["message"] == "new"
