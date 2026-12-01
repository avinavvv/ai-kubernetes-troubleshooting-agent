# Architecture

An **on-demand** troubleshooting system. It is not a Kubernetes controller or operator: nothing runs in a loop, work happens only when a user asks for an investigation.

```text
Frontend (Next.js)
    ↓  POST /investigate
FastAPI backend (orchestrator)          app/services/
    ↓
Kubernetes investigation layer          app/kubernetes/
    ↓
AI Kubernetes agent                     app/ai/
    ↓
LLM reasoning (OpenRouter via InsForge)
    ↓
Root cause + suggested fix
    ↓
Diagnosis shown in the frontend
```

## Backend layout

| Folder | Responsibility |
| --- | --- |
| `app/api/` | HTTP routes only. No business logic. |
| `app/core/` | Settings (env loading) and logging setup. |
| `app/kubernetes/` | Collect cluster evidence with read-only kubectl commands (see below). |
| `app/ai/` | Turn the evidence into a diagnosis with the LLM (see below). |
| `app/services/` | Orchestrate one investigation end to end. |
| `app/models/` | Pydantic request and response models. |

## Kubernetes investigation layer

`POST /investigate` → `services/investigation_service.py` runs these steps in order. A failing step is reported in `errors` and the rest still run.

| Step | Module | kubectl | Finds |
| --- | --- | --- | --- |
| Check pods | `pods.py` | `get pods -A` | CrashLoopBackOff, ImagePullBackOff, ErrImagePull, Pending (unschedulable), Error, OOMKilled, stuck ContainerCreating, NotReady |
| Collect logs | `logs.py` | `logs <pod> -c <container> --tail=200 [--previous]` | Only matching lines: missing env vars, connection errors, image/exec errors, startup errors, exceptions (max 20 per container + last 10 lines) |
| Analyze events | `events.py` | `get events -A --field-selector type=Warning` | FailedScheduling, BackOff, FailedMount, FailedPull, ErrImagePull, Unhealthy, grouped per object |
| Inspect deployments | `deployments.py` | `get deployments -A` | Fewer available replicas than desired, ProgressDeadlineExceeded, ReplicaFailure |
| Check networking | `network.py` | `get svc`, `get endpointslices`, CoreDNS pods | Selector mismatch, no ready endpoints, possible targetPort mismatch, CoreDNS not ready, DNS errors in logs |

`kubectl.py` is the only place that runs kubectl. It allows only `get`, `describe`, `logs`, `version` and `config view/current-context`, runs without a shell, and applies a timeout. In Docker it rewrites a `127.0.0.1` API server (kind, minikube) to `host.docker.internal`.

## AI Kubernetes agent

`app/ai/agent.py` runs after the investigation (skipped when the cluster is healthy):

| Step | Module | What it does |
| --- | --- | --- |
| Prompt Builder | `prompt_builder.py` | Compacts the evidence into fixed sections (Pod Status, Logs, Warning Events, Deployment Health, Networking) under a "Senior Kubernetes SRE" system prompt that asks for correlated root causes and a strict JSON answer. |
| LLM Client | `llm_client.py` | Calls OpenRouter `/chat/completions` with HTTPX, temperature 0, JSON mode. Retries timeouts and 5xx with backoff (1s, 2s) and rate limits (429) more patiently (Retry-After, or 10s and 20s, at most 30s); fails fast on other 4xx. Never logs the key. |
| Root Cause Analyzer | `root_cause.py` | Parses and validates the JSON into issues, most severe first. |
| Fix Recommendation Engine | `fixes.py` | Keeps only real `kubectl` commands, drops destructive ones (delete namespace/PVC, drain...), adds describe/verify commands if none were given, and pins every command to the investigated cluster with `--context`. |
| Confidence Engine | `confidence.py` | Counts independent evidence sources (pods, logs, events, deployments, network) that mention the affected resources and caps the model's confidence: 0→40%, 1→60%, 2→75%, 3→90%, 4+→100%. |

If the LLM call fails, `/investigate` still returns the evidence with `status: partial` and `diagnosis_error`.

## Choosing a cluster

`GET /clusters` (`kubernetes/clusters.py`) reads `kubectl config view`, which hides credentials, and returns only
names, server addresses and types. `POST /investigate` with a `context` builds a kubectl executor for that cluster,
after checking that the context really is in the kubeconfig. The investigation steps are the same for every cluster.

## Error handling

| Failure | Where it is handled | What the user sees |
| --- | --- | --- |
| Cluster unreachable, kubeconfig, login, permissions | `core/errors.py` classifies kubectl's message | HTTP 503/404 with title, message and things to check |
| One check fails | the other checks still run | warning above the diagnosis; never "healthy" |
| AI key, rate limit, credits, timeout | `LLMError.kind` | evidence is kept; amber box with advice and Try again |
| Anything unexpected | middleware in `main.py` | "Something went wrong" (stack trace only in the log) |
| Backend down, timeout, empty answer, expired sign-in | `frontend/src/services/api.ts` | `ProblemBox` component |

## Dashboard, auth, realtime and history (InsForge)

```text
Browser ──sign in (server action)──▶ InsForge Auth        cookies: access token (JS-readable), refresh token (httpOnly)
Browser ──subscribe investigations:<user_id>──▶ InsForge Realtime
Browser ──POST /investigate + Bearer token──▶ FastAPI
FastAPI ──GET /api/auth/sessions/current──▶ InsForge (who is this?)
FastAPI ──insert investigation_progress row per step (as the user)──▶ InsForge DB ──trigger "progress"──▶ Realtime ──▶ Browser
FastAPI ──insert/update investigations row (as the user)──▶ InsForge DB ──trigger "investigation_updated"──▶ Realtime ──▶ Browser
FastAPI ──kubectl + LLM──▶ diagnosis ──HTTP response──▶ Browser
Browser ──select investigations (RLS: own rows)──▶ InsForge DB  (history table)
```

FastAPI stays the orchestrator: it decides the steps and writes progress. InsForge only stores rows, enforces
row-level security, and pushes changes. The backend never holds an admin key; it writes with the user's own token.

| Piece | File |
| --- | --- |
| Token check (`Authorization: Bearer`) | `backend/app/core/auth.py` |
| History writes + progress | `backend/app/services/history.py` |
| Tables, RLS, realtime triggers | `insforge/001_investigations.sql` (history), `insforge/002_investigation_progress.sql` (per-step progress) |
| Sign in / sign up / verify / sign out (server actions) | `frontend/src/app/actions/auth.ts` |
| Session refresh | `frontend/src/proxy.ts`, `frontend/src/app/api/auth/refresh/route.ts` |
| Realtime subscription | `frontend/src/hooks/useInvestigationEvents.ts` |
| History query | `frontend/src/hooks/useHistory.ts` |

## Frontend layout

| Folder | Responsibility |
| --- | --- |
| `src/app/` | Pages (`/` dashboard, protected; `/login`), server actions, auth refresh route. |
| `src/components/` | Dashboard, progress list, diagnosis card, history table, login form. |
| `src/lib/insforge/` | InsForge browser and server clients. |
| `src/services/` | Axios client and API calls (with timeout and error messages). |
| `src/hooks/` | React Query hooks: health, history, realtime events. |
| `src/types/` | Shared TypeScript types matching backend models and the history table. |

## Status

- Step 1 (foundation): `/health` endpoint and homepage.
- Step 2 (investigation): `POST /investigate` returns structured evidence.
- Step 3 (AI reasoning): the same endpoint adds a diagnosis with root cause, fix, kubectl commands and confidence.
- Step 4 (dashboard): sign-in, live progress, diagnosis card and history, using InsForge for auth, realtime and storage.
- Step 5 (integration and testing): cluster picker, friendly errors, loading and empty states, failure scenarios.
