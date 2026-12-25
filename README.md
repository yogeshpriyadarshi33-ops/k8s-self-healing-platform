# Self-Healing Kubernetes Platform

[![remediator-ci](https://github.com/yogeshpriyadarshi33-ops/k8s-self-healing-platform/actions/workflows/remediator-ci.yaml/badge.svg)](https://github.com/yogeshpriyadarshi33-ops/k8s-self-healing-platform/actions/workflows/remediator-ci.yaml)

**A platform that repairs crashing pods and writes its own incident record.** Prometheus detects the failure, a Python service replaces the pod, and a GitHub Issue opens and closes with the incident.

| Result | Measured |
|---|---|
| Bad pod replaced to incident closed | **About 2 minutes**, no manual steps |
| Incident record | [Issue #1](https://github.com/yogeshpriyadarshi33-ops/k8s-self-healing-platform/issues/1), opened and closed automatically |
| Deployment method | 100% GitOps with Argo CD |

## The problem

Kubernetes restarts a crashing container, but it retries the same pod, waits longer each time, and leaves no record. Someone still gets paged to find the pod, replace it and write up what happened. This platform does those steps itself.

## How it works

```mermaid
flowchart TB
    Pod[Pod keeps crashing] --> Prom[Prometheus alert<br/>PodRestartingTooOften]
    Prom --> AM[Alertmanager<br/>only alerts marked remediate=true]
    AM -->|webhook| Bot[Remediator<br/>Python, Flask]
    Bot -->|delete the bad pod| New[Kubernetes starts a fresh pod]
    Bot -->|open| Issue[GitHub Issue]
    New --> OK[Alert resolves]
    OK -->|comment and close| Issue
```

## Guardrails

Automation that deletes pods needs limits:

- It acts only in an allowed namespace (`demo`).
- A cooldown per alert prevents restart storms.
- `DRY_RUN=true` logs what it would do without doing it.
- RBAC allows only get, list and delete on pods, in one namespace. The container runs as non-root.
- The GitHub token is a Kubernetes Secret and is never stored in Git.

## What is inside

| Area | Implementation |
|---|---|
| Cluster | kind, Kubernetes v1.37, on WSL2 |
| GitOps | Argo CD applications in [`argocd/`](argocd) |
| Monitoring | kube-prometheus-stack: Prometheus, Alertmanager, Grafana |
| Remediation | [Python service](remediator/app.py) using the Kubernetes and GitHub APIs |
| CI | Build, Trivy scan (fails on fixable CRITICAL), push to GHCR, update the tag in Git |
| Supply chain | Every GitHub Action pinned to a commit SHA |

## Problems I solved while building it

| Symptom | Cause | Fix |
|---|---|---|
| Grafana kept restarting | Out of memory: the limit was too low | Raised the limit in Git |
| Argo CD sync never finished | A Helm hook job for admission webhooks was stuck | Disabled the webhooks |
| `ComparisonError` afterwards | Operator TLS depended on that same job | Disabled operator TLS |
| Grafana password changed on every sync | Helm generated a new random secret each time | Used an existing Secret |

## Limits

- It runs on one laptop with a demo workload.
- Replacing a pod helps when the pod is in a bad state. It does not fix a bug in the code. That is what [SafeDeploy](https://github.com/yogeshpriyadarshi33-ops/safedeploy) is for: it stops bad releases before most users see them.

Setup steps and full notes: [docs/PROJECT-NOTES.md](docs/PROJECT-NOTES.md)
