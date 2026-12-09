# Postmortem: auth-service 502s during EU rollout

_Date: 2026-11-12 · Severity: SEV2 · Duration: 47 min · Author: on-call (platform)_

## Summary
During the eu-central rollout, roughly 18% of EU login requests returned **502 Bad Gateway** for 47 minutes. US traffic was not affected.

## Timeline (UTC)
- 09:02 auth-service scaled from 6 to 20 replicas in eu-central for launch traffic
- 09:05 Gateway 5xx alert fires (`Dashboards > Gateway > 5xx by upstream`, upstream = auth-service)
- 09:20 auth-service pods healthy, but logs show `timeout acquiring connection from pool`
- 09:38 Root cause found: `db.pool.max` still **20** in `values-eu.yaml` (copied from staging)
- 09:44 Hotfix: `db.pool.max` raised to **80**, rolled out
- 09:49 Error rate back to baseline

## Root cause
The EU Helm values were copied from staging, where auth-service runs 4 replicas. With 20 replicas sharing a pool max of 20, requests waited for a connection, hit the 5s gateway timeout and returned 502.

## What went well
- Alert fired within 3 minutes.
- Pool saturation panel made the cause obvious once someone looked at it.

## What went wrong
- No check that pool size matches replica count.
- First 15 minutes spent investigating the NAT gateway (red herring, see [runbook-gateway-5xx.md](runbook-gateway-5xx.md)).

## Action items
- [x] Raise `db.pool.max` to 80 in eu-central (done 09:44)
- [ ] CI check: fail the deploy if `db.pool.max < 4 × replicas` (owner: platform, due 2026-12-15)
- [ ] Add pool saturation > 80% alert (owner: auth team)
- [ ] Stop copying staging values into new regions; generate from template
