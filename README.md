# AI-kubernetes-SRE-agent

A read-only service that diagnoses a failing Kubernetes pod from its status, events and logs.

Diagnosis is **rule-based** today. No LLM is involved yet; see the roadmap.

## What it detects

| Issue | Signal used |
|---|---|
| CrashLoopBackOff | waiting reason, exit code, last log lines |
| OOMKilled | termination reason on an unready container |
| ImagePullBackOff | `ImagePullBackOff`, `ErrImagePull`, `InvalidImageName` |
| ContainerConfigError | `CreateContainerConfigError`, `CreateContainerError` |
| ProbeFailure | `Unhealthy` events while a container is unready |
| Unschedulable | `FailedScheduling` events on a pending pod |

Each finding has a probable cause, a next step and the evidence behind it.

## How it works

```mermaid
flowchart LR
    U[You] -->|POST /analyze| A[FastAPI]
    A -->|get pod, get logs, list events| K[Kubernetes API]
    K --> R[Rules] --> U
```

## Run the demo

Needs Docker, [kind](https://kind.sigs.k8s.io/), kubectl, curl and Python 3.

```bash
./demo/run.sh
```

It creates a local cluster, deploys the agent, starts three broken pods (crash loop, bad image, out of memory) and diagnoses each one.

## Run locally

Uses your current kubeconfig context.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

```bash
curl -X POST localhost:8000/analyze \
  -H 'Content-Type: application/json' \
  -d '{"namespace": "default", "pod_name": "crashloop"}'
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Safety

- The agent only makes `get` and `list` calls, and [`deploy/rbac.yaml`](deploy/rbac.yaml) grants nothing else.
- In the cluster it can read one namespace (`default`) until you add another RoleBinding. It cannot read Secrets.
- **There is no authentication**, and responses can include log lines. Keep the Service internal and never expose it publicly. Run locally, it can read whatever your kubeconfig can.

Design choices and limits: [docs/design.md](docs/design.md).

## Roadmap

- [ ] Authentication
- [ ] Redact secrets from log lines
- [ ] Metrics from Prometheus
- [ ] Optional LLM summary of the collected evidence
- [ ] Incident report and Slack notification

## License

MIT
