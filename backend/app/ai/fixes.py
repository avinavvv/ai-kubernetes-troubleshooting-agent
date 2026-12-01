"""Fix Recommendation Engine: keep the model's kubectl commands usable and safe.

The commands are suggestions shown to the user. This app never runs them.
"""

import re
import shlex

from app.models.diagnosis import Issue

# Destructive commands we never want to suggest, even if the model does.
BLOCKED = re.compile(r"\bdelete\s+(ns|namespaces?|pvc|persistentvolumeclaims?|pv|persistentvolumes?)\b|"
                     r"\bdelete\b.*--all(?![-\w])|\bdrain\b|\bcordon\b", re.I)


# Where a kubectl call starts: at the beginning, or after &&, ||, ;, | or $(
KUBECTL_CALL = re.compile(r"(^|&&|\|\||[;|]|\$\()(\s*)kubectl(?=\s)")
EXISTING_CONTEXT = re.compile(r"\s--context(?:=|\s+)(?:'[^']*'|\"[^\"]*\"|\S+)")


def pin_context(command: str, context: str) -> str:
    """Make the command run on the investigated cluster, whatever the user's current context is.

    Any context the model wrote itself is replaced with the right one.
    """
    command = EXISTING_CONTEXT.sub("", command)
    flag = f"kubectl --context {shlex.quote(context)}"
    return KUBECTL_CALL.sub(lambda m: f"{m.group(1)}{m.group(2)}{flag}", command)


def _verify_commands(issue: Issue) -> list[str]:
    """Fallback commands so every issue has a concrete next step."""
    kind, name, namespace = issue.resource.kind.lower(), issue.resource.name, issue.resource.namespace
    if not name:
        return []
    ns = f" -n {namespace}" if namespace else ""
    if kind == "deployment":
        return [f"kubectl describe deployment {name}{ns}", f"kubectl rollout status deployment/{name}{ns}"]
    if kind == "service":
        return [f"kubectl describe service {name}{ns}",
                f"kubectl get endpointslices{ns} -l kubernetes.io/service-name={name}"]
    if kind == "pod":
        return [f"kubectl describe pod {name}{ns}", f"kubectl logs {name}{ns} --previous"]
    return [f"kubectl describe {kind} {name}{ns}"] if kind else []


def recommend_fix(issue: Issue, context: str | None = None) -> Issue:
    commands = []
    for command in issue.kubectl_commands:
        command = command.strip().strip("`").strip()
        if command.startswith("$ "):
            command = command[2:]
        if command.startswith("kubectl ") and not BLOCKED.search(command) and command not in commands:
            commands.append(command)
    commands = commands or _verify_commands(issue)
    if context:
        commands = list(dict.fromkeys(pin_context(command, context) for command in commands))
    issue.kubectl_commands = commands
    if not issue.fix:
        issue.fix = "Inspect the resource with the commands below; the evidence was not enough for a specific fix."
    return issue
