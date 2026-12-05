"""Self-healing remediator: receives Alertmanager webhooks, restarts unhealthy pods,
and tracks each incident as a GitHub Issue (opened on firing, closed on resolve)."""
import logging
import os
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request
from kubernetes import client, config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("remediator")

GITHUB_REPO = os.environ.get("GITHUB_REPO", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
ALLOWED_NAMESPACES = {n.strip() for n in os.environ.get("ALLOWED_NAMESPACES", "demo").split(",") if n.strip()}
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"
COOLDOWN_SECONDS = int(os.environ.get("COOLDOWN_SECONDS", "120"))
LABEL = "auto-remediation"

config.load_incluster_config()
core = client.CoreV1Api()
app = Flask(__name__)
_last_action = {}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def gh(method, path, **kwargs):
    if not (GITHUB_REPO and GITHUB_TOKEN):
        log.warning("GitHub not configured; skipping %s %s", method, path)
        return None
    resp = requests.request(
        method,
        f"https://api.github.com/repos/{GITHUB_REPO}{path}",
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"},
        timeout=10,
        **kwargs,
    )
    if resp.status_code >= 300:
        log.error("GitHub %s %s failed: %s %s", method, path, resp.status_code, resp.text[:200])
        return None
    return resp.json()


def find_issue(fingerprint):
    issues = gh("GET", "/issues", params={"state": "open", "labels": LABEL, "per_page": 100}) or []
    return next((i for i in issues if fingerprint in i["title"]), None)


def restart_pod(namespace, pod):
    if DRY_RUN:
        log.info("[dry-run] would delete pod %s/%s", namespace, pod)
        return "dry-run (no action taken)"
    try:
        core.delete_namespaced_pod(pod, namespace)
        log.info("Deleted pod %s/%s; its Deployment will recreate it", namespace, pod)
        return "pod deleted, Deployment recreated it"
    except client.ApiException as e:
        if e.status == 404:
            return "pod already gone"
        raise


def handle_firing(alert):
    labels = alert["labels"]
    ns, pod, name, fp = labels.get("namespace"), labels.get("pod"), labels.get("alertname"), alert["fingerprint"]
    if ns not in ALLOWED_NAMESPACES or not pod:
        log.info("Skipping %s for %s/%s (namespace not allowed or no pod)", name, ns, pod)
        return
    if time.time() - _last_action.get(fp, 0) < COOLDOWN_SECONDS:
        log.info("Cooldown active for %s/%s; skipping", ns, pod)
        return
    _last_action[fp] = time.time()
    result = restart_pod(ns, pod)
    if find_issue(fp):
        return
    summary = alert.get("annotations", {}).get("summary", name)
    body = (
        f"**Alert:** `{name}`\n**Namespace/Pod:** `{ns}/{pod}`\n**Summary:** {summary}\n"
        f"**Started:** {alert.get('startsAt')}\n**Action:** {result} at {now()}\n\n"
        f"_Opened automatically by the remediator. It will close when the alert resolves._"
    )
    issue = gh("POST", "/issues", json={"title": f"[{name}] {ns}/{pod} ({fp})", "body": body, "labels": [LABEL]})
    if issue:
        log.info("Opened issue #%s", issue["number"])


def handle_resolved(alert):
    issue = find_issue(alert["fingerprint"])
    if not issue:
        return
    gh("POST", f"/issues/{issue['number']}/comments", json={"body": f"Alert resolved at {now()}. Closing automatically."})
    gh("PATCH", f"/issues/{issue['number']}", json={"state": "closed", "state_reason": "completed"})
    log.info("Closed issue #%s", issue["number"])


@app.post("/alerts")
def alerts():
    payload = request.get_json(force=True, silent=True) or {}
    for alert in payload.get("alerts", []):
        try:
            if alert.get("status") == "firing":
                handle_firing(alert)
            else:
                handle_resolved(alert)
        except Exception:
            log.exception("Failed to handle alert %s", alert.get("labels"))
    return jsonify(status="ok")


@app.get("/healthz")
def healthz():
    return "ok"
