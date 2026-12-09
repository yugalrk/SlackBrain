# Architecture Overview

_Owner: Platform team · Last reviewed: 2026-11-20_

## Regions
- **us-east** (primary, since 2024) and **eu-central** (added in the EU rollout, Nov 2026).
- Each region runs its own Kubernetes cluster, Postgres primary + 1 replica, and Redis.
- Traffic enters through the **api-gateway** (Envoy). EU outbound traffic goes through a single **NAT gateway** (`eu-nat-1`), which has a 55k concurrent connection limit.

## Services
| Service | Owns | Talks to |
|---|---|---|
| api-gateway | routing, rate limits, TLS | all services |
| auth-service | login, sessions, JWT issuing | Postgres (`auth` db), Redis |
| offers-service | offer catalogue, Smart Offers ranking | Postgres (`offers` db), recommender model |
| payouts-service | user payouts (PayPay, bank, gift cards) | Postgres (`payouts` db), payment providers |
| notifications | email / push | SES, FCM |

## Database connections
- Services connect to Postgres through **PgBouncer** (transaction pooling), one PgBouncer per region.
- Per-service pool size is set in Helm: `db.pool.max` in `charts/<service>/values-<region>.yaml`.
- Rule of thumb: `db.pool.max` ≥ 4 × replica count. auth-service runs 20 replicas in eu-central, so it needs at least 80. See [postmortem-2026-11-eu-auth-502.md](postmortem-2026-11-eu-auth-502.md) for what happens when it is too low.

## Decisions (ADR log)
- **ADR-014 (2026-10):** Sessions move from Postgres to Redis in Q1 2027 to cut auth-service DB load. Status: accepted, not started.
- **ADR-015 (2026-11):** Every payout request carries an `Idempotency-Key` header, generated once per payout and reused on every retry. Payment providers (PayPay in particular) treat a new key as a new payout.
- **ADR-016 (2026-11):** Recommender model upgrades in offers-service ship behind the `smart_offers_v2` feature flag with a memory canary first.

## Observability
- Grafana: `Dashboards > Auth > DB Pool` (panel 3 = pool saturation), `Dashboards > Gateway > 5xx by upstream`.
- Logs: Loki, label `service=<name>`.
- Alerts route to PagerDuty, see [on-call-guide.md](on-call-guide.md).
