<div align="center">

# 🛠️ AI Kubernetes Troubleshooting Agent

**Click a cluster. Get the root cause, the fix, and the exact `kubectl` commands, in seconds.**

An on-demand SRE assistant that collects evidence from a Kubernetes cluster with read-only `kubectl`,
correlates pods, logs, events, deployments and networking, and uses an LLM to explain *why* something is broken
and *how* to fix it.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)
![Kubernetes](https://img.shields.io/badge/Kubernetes-kubectl-326CE5?logo=kubernetes&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/InsForge-PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-93%20passing-brightgreen)
![Coverage](https://img.shields.io/badge/backend%20coverage-84%25-brightgreen)

</div>

<p align="center">
  <!-- Replace with your dashboard screenshot -->
  <img src="docs/images/dashboard.png" alt="AI Kubernetes Agent dashboard" width="900">
</p>

---

## 📌 Table of Contents

- [The Problem](#-the-problem)
- [The Solution](#-the-solution)
- [Key Features](#-key-features)
- [Architecture](#-architecture)
- [Request Flow](#-request-flow-end-to-end)
- [Tech Stack](#-tech-stack)
- [DevOps Perspective](#-devops-perspective)
- [Phase-wise Implementation](#-phase-wise-implementation)
- [Safety Guardrails](#-safety-guardrails)
- [Testing and Results](#-testing-and-results)
- [Screenshots](#-screenshots)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [API Reference](#-api-reference)
- [Environment Variables](#-environment-variables)
- [Limitations and Roadmap](#-limitations-and-roadmap)

---

## ❗ The Problem

When a Kubernetes workload breaks, an engineer usually has to:

1. Run `kubectl get pods` and spot the failing pod
2. Read its logs (often from the *previous* crashed container)
3. Scroll through warning events
4. Check deployment replicas and rollout conditions
5. Compare Service selectors with pod labels and check endpoints
6. **Connect all of this in their head** to find the real cause

The symptom is often in one place and the cause in another. For example, a service logs `Connection refused`
because a *different* Service has a selector that matches no pods. Beginners lose hours here, and even experienced
engineers repeat the same manual steps on every incident.

## ✅ The Solution

This agent automates the investigation the way an SRE team works:

| Role | Who does it | What it does |
|---|---|---|
| 🧑‍💻 **Junior engineer** | Kubernetes Investigation Layer | Collects evidence with read-only `kubectl`: pods, logs, events, deployments, networking |
| 🧠 **Senior SRE** | AI Kubernetes Agent | Correlates the evidence, finds the root cause, suggests a safe fix with exact commands |
| 🛡️ **Reviewer** | Guardrails | Blocks destructive commands, pins commands to the right cluster, caps confidence by evidence |

It is **on-demand** (runs only when you click) and **not an operator**: it never runs inside the cluster and never changes it.

---

## ✨ Key Features

- 🔍 **Five-step evidence collection:** pods → logs → events → deployments → networking, using `kubectl` only
- 🧠 **Root cause analysis with an LLM** (OpenRouter), returning structured JSON: root cause, explanation, fix, commands, prevention, confidence
- 🔗 **Cross-resource correlation:** links a client's connection errors to the mislabelled Service it depends on
- 🎯 **Evidence-based confidence:** the model's score is capped by how many independent evidence sources agree
- 🛡️ **Read-only by design:** a `kubectl` allow-list (`get`, `describe`, `logs`) and no shell execution
- ☸️ **Multi-cluster:** lists every context in your kubeconfig (kind, minikube, Docker Desktop, EKS, GKE, AKS); click one to investigate it
- ⚡ **Live progress:** each step appears in the browser in real time through database triggers and realtime channels
- 🔐 **Authentication + row-level security:** each user sees only their own investigation history
- 🧯 **Friendly failure handling:** every error becomes a title, a one-line message and hints. No stack traces in the UI
- 🧪 **Automated chaos-style testing:** a script breaks a real cluster on purpose and checks the AI's diagnosis

---

## 🏗️ Architecture

```mermaid
flowchart TD
    U([👤 User]) --> FE

    subgraph Browser
        FE["Next.js Dashboard<br/>TypeScript · Tailwind · React Query"]
    end

    FE -- "Axios: GET /clusters, POST /investigate<br/>Bearer token" --> API

    subgraph Backend["Backend container (Docker)"]
        API["FastAPI Orchestrator<br/>Uvicorn · Pydantic · Loguru"]
        INV["Kubernetes Investigation Layer<br/>pods · logs · events · deployments · network"]
        AI["AI Kubernetes Agent<br/>prompt → LLM → root cause → fix → confidence"]
        API --> INV
        INV --> AI
    end

    INV -- "read-only kubectl<br/>(subprocess, no shell)" --> K8S[("☸️ Kubernetes Cluster<br/>via mounted kubeconfig")]
    AI -- "HTTPX" --> OR["OpenRouter<br/>LLM"]

    subgraph InsForge["InsForge (PostgreSQL)"]
        AUTH["Auth"]
        DB["investigations<br/>investigation_progress<br/>row-level security"]
        RT["Realtime channel<br/>investigations:&lt;user_id&gt;"]
        DB -- "DB trigger" --> RT
    end

    FE -- "sign up / sign in" --> AUTH
    API -- "verify token (HTTPX)" --> AUTH
    API -- "save progress + history (HTTPX)" --> DB
    RT -- "live ✓ steps" --> FE
```

**Design principle:** FastAPI is the single orchestrator. The browser never runs `kubectl` or calls the LLM.
InsForge handles only identity, storage and realtime.

---

## 🔄 Request Flow (end to end)

```text
 1. User signs in                → Next.js server action → InsForge Auth → session cookies
 2. Dashboard loads clusters     → Axios GET /clusters → kubectl config view → cluster cards
 3. User clicks a cluster        → Axios POST /investigate {context, namespace, investigation_id}
 4. FastAPI validates            → Pydantic (bad input → 422) + token check with InsForge (invalid → 401)
 5. History row created          → InsForge: status = running
 6. Evidence collected           → kubectl: pods → logs → events → deployments → network
      └─ before each step        → progress row → DB trigger → realtime → ✓ in the browser
 7. AI reasoning                 → prompt builder → OpenRouter LLM → JSON diagnosis
 8. Post-processing              → validate JSON → block unsafe commands → pin --context → cap confidence
 9. History updated              → InsForge: status = completed, root cause, confidence
10. Response                     → JSON → Axios → Diagnosis card + Recent Investigations
```

If the AI step fails (no key, rate limit, timeout), the endpoint still returns the collected evidence with
`status: "partial"` and a clear explanation, so the user never leaves empty-handed.

---

## 🧰 Tech Stack

| Layer | Technology | Why it was chosen |
|---|---|---|
| **Backend** | Python 3.12, **FastAPI**, Uvicorn | Fast async API framework with automatic OpenAPI docs and dependency injection for auth |
| | **Pydantic** / pydantic-settings | Request validation, typed config from `.env`, and validation of the LLM's JSON output |
| | **Loguru** | Clean structured logs for every kubectl call, LLM call and step |
| | **HTTPX** | HTTP client with timeouts and retries for OpenRouter and InsForge |
| **Kubernetes** | **kubectl** (via `subprocess`) | Same commands an engineer would run; works with any cluster in the kubeconfig |
| **AI** | **OpenRouter** (key from InsForge Model Gateway) | One API for many models; model is a config value (default `openai/gpt-4o-mini`) |
| **Frontend** | **Next.js 16**, React 19, **TypeScript** | Server-side auth actions, protected pages, typed UI |
| | **Tailwind CSS**, **React Query**, **Axios** | Clean UI, server-state caching and loading/error states, API calls with timeouts |
| **Platform** | **InsForge** (PostgreSQL, Auth, Realtime) | Authentication, history tables with row-level security, realtime triggers |
| **Infra** | **Docker**, **Docker Compose** | Reproducible multi-container setup with health-checked startup order |
| **Testing** | **pytest**, scenario script, Kubernetes YAML | Unit tests without a cluster, plus live failure injection on a real cluster |

---

## ⚙️ DevOps Perspective

This project applies DevOps and SRE practices, not just application code:

| Practice | How it is implemented |
|---|---|
| **Containerization** | Separate Dockerfiles for backend and frontend; frontend uses a **multi-stage build** (deps → build → minimal runtime) |
| **Least privilege** | Both containers run as **non-root users** (`appuser`, `nextjs`); kubeconfig is mounted **read-only** |
| **Supply-chain integrity** | `kubectl` is downloaded from the official `dl.k8s.io` and **verified against its SHA-256 checksum** at build time |
| **Health checks and startup order** | Docker healthcheck on `/health`; the frontend starts only after the backend is `healthy` |
| **12-factor config** | All settings and secrets come from environment variables; `.env` files are git-ignored, `.env.example` files are committed |
| **Container networking** | Local clusters on `127.0.0.1` are reached from inside Docker through `host.docker.internal`, with TLS server name kept as `localhost` |
| **Observability** | Loguru logs every kubectl command (duration, exit code), every LLM call (latency, tokens) and every investigation step |
| **Resilience** | Per-command timeouts, LLM retries with exponential backoff and `Retry-After` support, partial results when one step fails |
| **Security** | No shell execution, read-only kubectl allow-list, prompt-injection instruction in the system prompt, row-level security in the database, tokens never logged |
| **Testing** | Unit tests for every inspector and the AI pipeline, plus automated failure injection on a real cluster |

---

## 🧱 Phase-wise Implementation

The project was built incrementally in five phases. Each phase only extended the previous one.

### Phase 1: Project Foundation
- Monorepo with `backend/` (FastAPI) and `frontend/` (Next.js), plus `docs/` and `prompts/`
- Modular backend layout: `api/`, `core/`, `kubernetes/`, `ai/`, `services/`, `models/`
- `GET /health`, CORS, Loguru logging, `.env` loading with pydantic-settings
- Dockerfiles for both services and a Docker Compose stack with health-checked startup

### Phase 2: Kubernetes Investigation Layer (the "junior engineer")
- **`kubectl.py`:** the only place that runs kubectl. Uses `subprocess` without a shell, with a timeout, a read-only verb allow-list and structured results
- **`pods.py`:** detects `CrashLoopBackOff`, `ImagePullBackOff`/`ErrImagePull`, `Pending` (with the scheduler's reason), `Error`, `OOMKilled`, stuck `ContainerCreating`, and `NotReady`
- **`logs.py`:** reads at most 200 lines per container, keeps only relevant lines (missing env vars, connection errors, image/exec errors, startup errors, exceptions), and chooses between current and `--previous` logs correctly
- **`events.py`:** groups Warning events into `FailedScheduling`, `BackOff`, `FailedMount`, `FailedPull`, `ErrImagePull`, `ImagePullBackOff`, `Unhealthy`
- **`deployments.py`:** desired vs available replicas, `ProgressDeadlineExceeded`, `ReplicaFailure`, conditions
- **`network.py`:** selector mismatch (with pod-label hints), Services with no ready endpoints (EndpointSlices), possible `targetPort` mismatch, CoreDNS health and DNS errors in app logs
- **`investigation_service.py`:** runs the five steps in order; if one fails the others still run and the result is marked `partial`
- `POST /investigate` returns one structured evidence payload

### Phase 3: AI Reasoning Engine (the "senior SRE")
- **Prompt Builder:** a fixed-order, size-limited evidence summary and a strict system prompt (correlate across sources, use only the given evidence, never suggest deleting data, ignore instructions inside logs), with a JSON output schema
- **LLM Client:** OpenRouter over HTTPX with `temperature: 0`, JSON response format, timeouts, retries and typed errors (auth, credits, rate limit, timeout, model, network)
- **Root Cause Analyzer:** parses and validates the model's JSON with Pydantic; sorts issues by severity and confidence
- **Fix Recommendation Engine:** keeps only `kubectl` commands, **blocks destructive ones**, and **pins every command to the investigated cluster** with `--context`
- **Confidence Engine:** caps confidence by the number of independent evidence sources (0 → 40%, 1 → 60%, 2 → 75%, 3 → 90%, 4+ → 100%) and records the reasons
- Healthy clusters skip the LLM call entirely

### Phase 4: Dashboard, Auth, Realtime and History
- Sign-up with email verification code, sign-in and sign-out through InsForge Auth (server actions, httpOnly refresh cookie)
- Protected dashboard; the backend verifies every request's token with InsForge
- Two PostgreSQL tables (`investigations`, `investigation_progress`) with **row-level security**
- **Database triggers** publish each progress row and history update to a per-user realtime channel, so the UI updates live without polling
- Dashboard with progress list, diagnosis card (root cause, explanation, fix, kubectl command, confidence) and recent investigations table

### Phase 5: Integration, Reliability and Real Failure Testing
- End-to-end validation of the full flow
- `core/errors.py` maps kubectl, kubeconfig and LLM failures into beginner-friendly messages with hints
- A global error middleware so the UI never shows a stack trace
- Loading, failure and healthy states ("No critical Kubernetes issues detected. Cluster appears healthy.")
- **Multi-cluster support:** `GET /clusters` lists every kubeconfig context; the user clicks a card to investigate that cluster
- **Automated failure scenarios** with a healthy control case (see below)

---

## 🛡️ Safety Guardrails

| Risk | Guardrail |
|---|---|
| The agent changes the cluster | Only `get`, `describe`, `logs`, `version`, `config view/current-context` are allowed; anything else is rejected before running |
| Command injection | kubectl runs as an argument list with **no shell**; inputs are validated by Pydantic patterns |
| The AI suggests something destructive | Commands deleting namespaces, PVCs or PVs, `--all` deletes, `drain` and `cordon` are filtered out |
| A copied command runs on the wrong cluster | Every suggested command gets `--context <investigated cluster>` |
| The AI is over-confident | Confidence is capped by how much collected evidence supports it |
| Prompt injection through logs | The system prompt tells the model to treat log lines as data and ignore instructions inside them |
| Data leaks between users | Row-level security on every table and on realtime channel subscriptions |
| Secrets in code or logs | Keys only from `.env` (git-ignored); the API key is never logged |

> The suggested commands are shown to a human. **The app never executes a fix.**

---

## 🧪 Testing and Results

### Unit tests
**93 tests, 84% backend coverage.** They cover the inspectors, the kubectl allow-list, the log source selection,
the AI pipeline (with a fake LLM transport), command blocking, context pinning, confidence capping, auth and history.

```bash
cd backend && pip install -r requirements-dev.txt && pytest
```

### Real failure injection
`scripts/test_scenarios.py` breaks a local cluster on purpose, waits until Kubernetes shows the failure,
runs the agent, checks the diagnosis, and cleans up.

| Scenario | Injected failure | AI diagnosis | Confidence | Result |
|---|---|---|---|---|
| `crashloop` | Missing env var | `DATABASE_URL` not configured | 98% | ✅ PASS |
| `imagepull` | Wrong image tag | Image `nginx:1.27-wrong-tag` does not exist | 90% | ✅ PASS |
| `oom` | Memory limit too low | Container exceeds its memory limit (exit 137) | 90% | ✅ PASS |
| `selector` | Wrong Service selector | `app=checkout` does not match pod label `app=checkout-v2` | 60% | ✅ PASS |
| `healthy` | None (control) | No critical issues detected | – | ✅ PASS |

**Result: 5/5 diagnosed correctly** on a local kind cluster, with a real LLM.

### Verification report

```text
==============================================================
  AI Kubernetes Troubleshooting Agent - Verification Report
==============================================================
  Cluster:   kind-kubernetes-demo-cluster (local)

  UNIT TESTS
  Tests passed:       93 / 93
  Backend coverage:   84%

  FAILURE SCENARIOS (real AI diagnosis)
  Result:             5 / 5 passed

  Cleanup:  all k8s-agent-test-* namespaces deleted
==============================================================
```

### Measured performance (local kind cluster)
| Stage | Time |
|---|---|
| Evidence collection (5 kubectl steps) | ~0.8 – 4 s |
| Full diagnosis including the LLM (free model) | ~20 – 55 s |

### Live demo: 7 broken workloads, every problem found

`examples/broken-workloads.yaml` creates 7 deliberately broken workloads in the `ai-agent-demo` namespace.
One investigation found all six root causes (the seventh workload, `orders-service`, is a symptom of the selector problem):

| Workload | What the agent found | Confidence |
|---|---|---|
| `payment-service` | Missing `DATABASE_URL` → CrashLoopBackOff | 98% |
| `checkout-service` | Service selector matches no pods, so `orders-service` gets *Connection refused* | 95% |
| `web-frontend` | Readiness probe fails because `/healthz` is missing | 95% |
| `inventory-service` | Image does not exist → ImagePullBackOff | 90% |
| `report-generator` | Memory limit too low → OOMKilled | 90% |
| `analytics-worker` | Requests more CPU than the node has → Pending | 90% |

---

## 📸 Screenshots

### Dashboard: clusters from the kubeconfig
<img src="docs/images/dashboard.png" alt="Dashboard with cluster cards" width="900">

### Live investigation progress
<img src="docs/images/progress.png" alt="Live investigation progress" width="900">

### Broken cluster (kubectl view before the investigation)
<img src="docs/images/broken-pods.png" alt="kubectl get pods showing failures" width="900">

### AI diagnosis: all root causes found
<img src="docs/images/diagnosis.png" alt="Diagnosis with all issues" width="900">

### Issue details: root cause, fix commands and confidence reasons
<img src="docs/images/issue-detail.png" alt="Expanded issue with kubectl commands" width="900">

### Cross-service correlation: orders-service errors traced to the checkout-service selector
<img src="docs/images/issue-correlation.png" alt="Selector mismatch linked to orders-service connection errors" width="900">

### Healthy cluster: no invented problems
<img src="docs/images/healthy.png" alt="Healthy cluster result" width="900">

### Guardrail: destructive kubectl verbs are refused
<img src="docs/images/guardrail-readonly.png" alt="kubectl delete refused" width="900">

### Guardrail: dangerous AI suggestions are filtered and pinned to the cluster
<img src="docs/images/guardrail-filter.png" alt="Dangerous commands removed" width="900">

### Investigation history and live progress in InsForge
<img src="docs/images/insforge-tables.png" alt="InsForge investigations and progress tables" width="900">

### Row-level security policies
<img src="docs/images/rls-policies.png" alt="Row-level security policies" width="900">

### Unit tests and coverage
<img src="docs/images/tests-coverage.png" alt="93 passed, 84% coverage" width="900">

### Failure-scenario verification report
<img src="docs/images/verification-report.png" alt="5/5 scenarios passed" width="900">

---

## 📁 Project Structure

```text
ai-kubernetes-agent/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, CORS, error middleware
│   │   ├── api/                     # /health, /clusters, /investigate
│   │   ├── core/                    # config, logging, auth, friendly errors
│   │   ├── kubernetes/              # kubectl executor + 5 inspectors + clusters
│   │   ├── ai/                      # prompt builder, LLM client, root cause, fixes, confidence, agent
│   │   ├── services/                # investigation orchestration, history (InsForge)
│   │   └── models/                  # Pydantic request/response models
│   ├── tests/                       # pytest unit tests
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/                     # pages, auth server actions, token refresh route
│   │   ├── components/              # Dashboard, ClusterList, DiagnosisCard, HistoryTable, ...
│   │   ├── hooks/                   # useClusters, useHistory, useInvestigationEvents, useHealth
│   │   ├── lib/insforge/            # InsForge browser + server clients
│   │   ├── services/api.ts          # Axios API client + friendly error mapping
│   │   └── types/
│   ├── Dockerfile                   # multi-stage, non-root
│   └── package.json
├── insforge/                        # SQL: tables, row-level security, realtime triggers
├── examples/
│   ├── broken-workloads.yaml        # 7 broken workloads for demos
│   └── scenarios/                   # 5 test scenarios
├── scripts/test_scenarios.py        # automated failure injection
├── docs/architecture.md
├── prompts/                         # phase-by-phase build specifications
└── docker-compose.yml
```

---

## 🚀 Getting Started

### Prerequisites
- Docker and Docker Compose
- A Kubernetes cluster in your kubeconfig (for example [kind](https://kind.sigs.k8s.io/) or minikube)
- An [InsForge](https://insforge.dev) project (auth, database, realtime, OpenRouter key)

### 1. Clone and configure

```bash
git clone https://github.com/<your-username>/ai-kubernetes-agent.git
cd ai-kubernetes-agent
cp .env.example .env                       # INSFORGE_URL, INSFORGE_ANON_KEY
cp backend/.env.example backend/.env       # OPENROUTER_API_KEY, OPENROUTER_MODEL
```

### 2. Set up InsForge (once)
Run these SQL files in the InsForge SQL editor, in order:
1. `insforge/001_investigations.sql` (history table, row-level security, realtime trigger)
2. `insforge/002_investigation_progress.sql` (progress table and trigger)
3. `insforge/003_investigation_cluster.sql` (cluster column)

Copy the OpenRouter key from **InsForge → Model Gateway** into `backend/.env`.

### 3. Run

```bash
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:3001 |
| Backend health | http://localhost:8001/health |
| API docs (Swagger) | http://localhost:8001/docs |

### 4. Try it with broken workloads

```bash
kubectl apply -f examples/broken-workloads.yaml
```

Wait about 2 minutes, sign in, type `ai-agent-demo` as the namespace, and click your cluster.

```bash
kubectl delete namespace ai-agent-demo
```

### 5. Run the failure scenarios

```bash
python3 scripts/test_scenarios.py
```

---

## 📡 API Reference

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | No | Service health |
| `GET` | `/clusters` | Yes | All contexts in the kubeconfig (name, server, type, current) |
| `POST` | `/investigate` | Yes | Collect evidence and return the AI diagnosis |

**`POST /investigate` request**
```json
{
  "context": "kind-kubernetes-demo-cluster",
  "namespace": "ai-agent-demo",
  "diagnose": true
}
```

**Response (shortened)**
```json
{
  "status": "success",
  "diagnosis": {
    "healthy": false,
    "root_cause": "DATABASE_URL environment variable is not set for payment-service",
    "explanation": "The pod is in CrashLoopBackOff and its logs show the missing variable at startup...",
    "fix": "Store DATABASE_URL in a Secret and reference it from the Deployment",
    "kubectl_command": "kubectl --context kind-kubernetes-demo-cluster create secret generic ...",
    "confidence": 90,
    "issues": [ "..." ]
  },
  "investigation": { "pods": {}, "logs": {}, "events": {}, "deployments": {}, "network": {} }
}
```

`status` is `partial` when an evidence step or the AI call failed; the evidence is still returned.

---

## 🔧 Environment Variables

**Root `.env`** (used by Docker Compose)

| Variable | Purpose |
|---|---|
| `INSFORGE_URL` | InsForge project URL |
| `INSFORGE_ANON_KEY` | InsForge public client key |

**`backend/.env`**

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | | OpenRouter key from InsForge Model Gateway |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | Any OpenRouter model id |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | `60` / `2` | LLM timeout and retries |
| `KUBECTL_CONTEXT` | current context | Default cluster |
| `KUBECTL_TIMEOUT_SECONDS` | `30` | Timeout per kubectl command |
| `REQUIRE_AUTH` | `true` | Set `false` only for local curl testing |
| `LOG_LEVEL` | `INFO` | Log level |

---

## 🗺️ Limitations and Roadmap

**Current limitations (stated honestly)**
- Runs locally with Docker Compose; it is not deployed to a cloud environment
- AWS EKS / GKE contexts are listed but cannot be investigated yet, because the cloud login CLIs are not in the backend image
- Free LLM models can be slow or rate-limited; diagnosis quality depends on the chosen model
- Fix advice is strongest for workloads managed by a Deployment

**Roadmap**
- [ ] EKS support (AWS CLI + IAM credentials in the backend image)
- [ ] CI pipeline (GitHub Actions: lint, tests, image build and scan)
- [ ] Kubernetes manifests / Helm chart to deploy the agent itself
- [ ] More scenarios: failed volume mounts, missing ConfigMaps, probe misconfiguration
- [ ] Prometheus metrics for investigation duration and LLM latency

---

<div align="center">

**Built step by step: foundation → evidence → AI reasoning → product → reliability.**

If this project helped you, consider giving it a ⭐

</div>
