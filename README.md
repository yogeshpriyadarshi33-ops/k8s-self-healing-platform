# Self-Healing Kubernetes Platform

A local SRE platform that **detects failing pods, fixes them automatically, and records every incident as a GitHub Issue**, deployed entirely with GitOps.

## How it works
~~~text
Pod crash-loops -> Prometheus alert (PodRestartingTooOften) -> Alertmanager webhook
-> Python remediator restarts the pod + opens a GitHub Issue
-> alert resolves -> remediator comments and closes the Issue
~~~

## Stack
| Layer | Tools |
|---|---|
| Cluster | kind (Kubernetes v1.37) on WSL2 + Docker |
| GitOps | Argo CD (apps declared in `argocd/`) |
| Monitoring | kube-prometheus-stack: Prometheus, Alertmanager, Grafana |
| Remediation | Python (Flask, Kubernetes client, GitHub REST API) |
| Demo app | podinfo with liveness/readiness probes and resource limits |

## Repository layout
- `apps/podinfo/`: demo workload (Deployment + Service)
- `apps/remediator/`: remediator Deployment, least-privilege RBAC, alert rule
- `argocd/`: Argo CD Applications (podinfo, monitoring, remediator)
- `remediator/`: remediator source code and Dockerfile
- `cluster/`: kind cluster config (1 control-plane + 1 worker)

## Remediator guardrails
- Namespace allow-list (only acts in `demo`)
- Per-alert cooldown to avoid restart storms
- Dry-run mode (`DRY_RUN=true`)
- Non-root container, RBAC limited to get/list/delete pods in one namespace
- GitHub token stored as a Kubernetes Secret, never in Git

## Demo result
A pod was crashed 3 times. Within about 2 minutes the remediator deleted it (the Deployment recreated it) and opened Issue #1; about 2 minutes later the alert resolved and the Issue was closed automatically.

## Incidents I debugged while building this
1. **Grafana OOMKilled**: memory limit too low; raised it via Git.
2. **Argo CD sync stuck on a Helm hook**: kube-prometheus-stack admission-webhook job; disabled the webhooks.
3. **ComparisonError after that change**: operator TLS needed the certgen job; disabled operator TLS.
4. **Grafana password changed on every sync**: Helm generates a random secret on each render (fix planned: existingSecret).

## Roadmap
- [ ] GitHub Actions CI: build, Trivy scan, push to GHCR
- [ ] Fixed Grafana credentials via existingSecret
- [ ] Phase 2: the same platform on Azure AKS
