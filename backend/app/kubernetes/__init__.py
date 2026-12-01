"""Kubernetes investigation layer.

Each module collects one kind of evidence using kubectl (never the Python SDK):

- kubectl.py      run kubectl safely (read-only commands only)
- pods.py         find unhealthy pods
- logs.py         pull the relevant lines from failing containers' logs
- events.py       summarize Warning events
- deployments.py  find deployments that are not fully available
- network.py      find services with no matching pods / no ready endpoints, and DNS problems

Every module splits "fetch" (calls kubectl) from "analyze" (pure function on the JSON),
so the analysis can be unit tested without a cluster.
"""
