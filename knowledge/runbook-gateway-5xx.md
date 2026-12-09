# Runbook: api-gateway 5xx spike

Use when the `Gateway 5xx rate` alert fires.

## 1. Which upstream?
Open `Dashboards > Gateway > 5xx by upstream`. Note the service and the status code.

| Code | Usually means |
|---|---|
| 502 | upstream reachable but failed or timed out waiting on a dependency (often DB pool) |
| 503 | no healthy upstream pods (crashloop, OOMKilled, failed readiness) |
| 504 | gateway timed out reaching the upstream at all (network, NAT, overloaded node) |

## 2. 502 from a healthy service
1. Check DB pool saturation: `Dashboards > Auth > DB Pool`, panel 3 (same layout for other services).
2. Search logs: `{service="<name>"} |= "acquiring connection"`.
3. If saturated: compare `db.pool.max` in `values-<region>.yaml` with replica count (needs ≥ 4 × replicas). Past case: [postmortem-2026-11-eu-auth-502.md](postmortem-2026-11-eu-auth-502.md).

## 3. 503
1. `kubectl get pods -n <service> -o wide`, look for `CrashLoopBackOff` or `OOMKilled`.
2. If OOMKilled after a deploy: roll back (`kubectl rollout undo deploy/<service>`), then raise memory limits in a reviewed PR.
3. Note: `kubectl rollout undo` does **not** revert ConfigMaps. Re-apply the previous ConfigMap from git if config changed in the same deploy.

## 4. 504 (EU only)
1. Check NAT gateway connections for `eu-nat-1` (limit 55k).
2. If above 50k, scale out NAT or shed non-critical outbound calls (notifications first).

## Escalate
If not resolved in 20 minutes or customer impact > 10%, declare a SEV per [on-call-guide.md](on-call-guide.md).
