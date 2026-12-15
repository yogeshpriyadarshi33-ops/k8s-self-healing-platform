# Project 1: Self-Healing Kubernetes Platform (complete notes)

**Repo:** https://github.com/yogeshpriyadarshi33-ops/k8s-self-healing-platform
**Status:** ✅ 100% complete (Days 0–7)
**One line:** a GitOps-managed Kubernetes platform that detects crash-looping pods with Prometheus, fixes them automatically, and records every incident as a GitHub Issue that opens and closes itself.

---

## 1. The problem it solves

When a pod keeps crashing at 3 a.m., a human normally gets paged, logs in, finds the pod, restarts it and writes an incident note. This platform does all of that automatically:

1. **Detect:** Prometheus notices a pod restarting too often.
2. **Decide:** Alertmanager routes only alerts marked `remediate="true"` to the bot.
3. **Fix:** the remediator deletes the bad pod, so Kubernetes recreates a fresh one.
4. **Record:** the remediator opens a GitHub Issue, and closes it when the alert resolves.

## 2. Architecture

```
            GitHub repo (single source of truth)
                         │  Argo CD watches it
                         ▼
┌──────────────── kind cluster "sre-lab" (WSL2) ────────────────┐
│ argocd      Argo CD v3.6.4 (Helm, insecure mode)              │
│ demo        podinfo (3 replicas)          ◄── kube-state-metrics│
│ monitoring  kube-prometheus-stack 94.4.1                       │
│             Prometheus ─ alert rule ─► Alertmanager            │
│ remediator  Flask bot  ◄── webhook ─────────┘                  │
└────────────────────────────────────────────────────────────────┘
        remediator ──► deletes pod in `demo`
        remediator ──► opens/closes GitHub Issue (matched by alert fingerprint)

CI (GitHub Actions): build → Trivy scan → push to GHCR → bump image tag in Git → Argo CD deploys
```

## 3. Components and key settings

| Piece | Details |
|---|---|
| Cluster | kind `sre-lab`, Kubernetes v1.37, 1 control-plane and 1 worker, on WSL2 Ubuntu 26.04 with Docker Engine. WSL is capped at 5 GB RAM. |
| Argo CD | v3.6.4 installed with Helm in insecure mode. Manages 3 apps: `podinfo`, `monitoring`, `remediator`. |
| podinfo | Demo app in namespace `demo`, scaled to 3 replicas through Git |
| Monitoring | kube-prometheus-stack 94.4.1, deployed as an Argo CD Helm source. Admission webhooks disabled, operator TLS disabled, Grafana memory limit 512Mi, Grafana admin from `existingSecret: grafana-admin`. |
| Alert rule | `PodRestartingTooOften`: `increase(kube_pod_container_status_restarts_total{namespace="demo"}[3m]) >= 2`, held for 30s, label `remediate="true"` |
| Alertmanager | Routes `remediate="true"` to `http://remediator.remediator.svc:8080/alerts` |
| Remediator | Python Flask. Deletes the pod in `demo` and opens or closes a GitHub Issue, matched by alert fingerprint. |
| CI | `.github/workflows/remediator-ci.yaml`: build → **Trivy** (fail on fixable CRITICAL) → push to **GHCR** → sed new tag into `apps/remediator/remediator.yaml` → commit `[skip ci]` |
| Supply chain | Actions pinned by commit SHA (checkout `11d5960…`, trivy-action v0.35.0 `57a97c7…`), because of the March 2026 trivy-action compromise |
| Image | `ghcr.io/yogeshpriyadarshi33-ops/remediator:c0df848` (public package) |

**Repo layout**
```
apps/podinfo/deployment.yaml
apps/remediator/remediator.yaml, alert-rules.yaml
argocd/podinfo-app.yaml, monitoring-app.yaml, remediator-app.yaml
remediator/app.py, Dockerfile, requirements.txt
cluster/kind-config.yaml
.github/workflows/remediator-ci.yaml
README.md
```

## 4. Build timeline (commit history, oldest first)

`691e6a3` init → `521aff6` podinfo → `6add4df` Argo CD podinfo → `86d9155` scale to 3 → `68125c8` monitoring → `60e7664` Grafana 512Mi → `2f9477b` webhooks off → `15c7e8b` TLS fix → `5d9cde2` remediator → `4995ca4` alerting → `dca6d32` README → `c0df848` CI → `5c6b51a` bot deploys image c0df848 → `6fa52ce` Grafana existingSecret → `8c18d92` docs: CI badge, pipeline section, roadmap

## 5. Problems hit and how they were fixed (great interview material)

| Problem | Root cause | Fix |
|---|---|---|
| Grafana kept restarting | **OOMKilled**: the memory limit was too low | Raised the limit to 512Mi in Git |
| Argo CD sync stuck forever | The chart's admission-webhook "create" hook job never finished | Disabled admission webhooks, ran the missed `kubectl apply`, and terminated the stuck operation (patched `status.operationState.phase=Terminating`) |
| `ComparisonError` on monitoring | The Prometheus operator's TLS settings conflicted | `prometheusOperator.tls.enabled=false`, then hard refresh and sync |
| Grafana password changed on every sync | The chart generated a random secret on each render | Created our own secret `grafana-admin` and pointed the chart at it with `existingSecret` |
| Docker install skipped in WSL | Docker Desktop's `docker` shim was on the PATH | Installed Ubuntu's own `docker.io` package and made Ubuntu the default WSL distro |
| README heredoc broke | Nested triple backticks inside the heredoc | Used `~~~` fences instead |

## 6. Proof it works

- **Remediator logs (UTC):** pod deleted at 10:26:19, **Issue #1 opened** at 10:26:22, **Issue #1 closed** at 10:28:27.
- **CI run 47514942385** succeeded; the cluster now pulls the image from GHCR.
- Grafana login works with the fixed password.

## 7. Everyday commands

```bash
# UIs (each in its own terminal; re-run if a pod restarts)
kubectl port-forward -n argocd svc/argocd-server 8081:80          # http://localhost:8081
kubectl port-forward -n monitoring svc/monitoring-grafana 3000:80 # http://localhost:3000
kubectl port-forward -n demo svc/podinfo 8080:80                  # http://localhost:8080

# Passwords
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
cat ~/.grafana-password            # Grafana user: admin

# Trigger the self-healing demo: make a podinfo pod crash repeatedly, then watch
kubectl logs -n remediator deploy/remediator -f
```

## 8. Rebuild from zero (if the cluster is lost)

Approximate order. Check each file in the repo for exact values.
```bash
cd ~/k8s-self-healing-platform
kind create cluster --name sre-lab --config cluster/kind-config.yaml
helm repo add argo https://argoproj.github.io/argo-helm && helm repo update
helm install argocd argo/argo-cd -n argocd --create-namespace --set 'configs.params.server\.insecure=true'
kubectl create namespace monitoring
kubectl create secret generic grafana-admin -n monitoring \
  --from-literal=admin-user=admin --from-literal=admin-password="$(cat ~/.grafana-password)"
# Re-create the GitHub token secret the remediator uses (see apps/remediator/remediator.yaml for its name)
kubectl apply -f argocd/
```

## 9. How to explain it in an interview (30 seconds)

> "I built a self-healing Kubernetes platform, fully GitOps with Argo CD. Prometheus detects pods that restart too often, Alertmanager routes only remediable alerts to a Python remediator I wrote, which deletes the bad pod and opens a GitHub Issue that closes itself when the alert resolves. The remediator ships through GitHub Actions with a Trivy gate, pushes to GHCR, and the pipeline commits the new tag so Argo CD deploys it. Actions are pinned by SHA after the 2026 trivy-action compromise. Along the way I debugged OOMKills, stuck sync hooks and TLS comparison errors."

## 10. Optional extras still open

- Record a 2-minute demo video and write a LinkedIn post (drafts were prepared)
- `gh repo edit` description and topics, and pin the repo on your profile
- Phase 2: move to **Azure AKS** once Azure access is available
