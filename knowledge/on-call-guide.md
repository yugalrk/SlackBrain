# On-call Guide

## Rotation
- Weekly rotation, handover Mondays 10:00 CET. Primary + secondary.
- Schedule and overrides live in PagerDuty (`Engineering Primary` schedule).

## Severity levels
| Sev | Definition | Response |
|---|---|---|
| SEV1 | Full outage, payouts failing, or data loss | Page primary + secondary + engineering manager. Incident channel within 10 min. Status page update within 15 min. |
| SEV2 | Major feature degraded or one region impaired (e.g. EU logins failing) | Page primary. Incident channel within 15 min. |
| SEV3 | Minor degradation, workaround exists | Handle in working hours, ticket in Linear. |

## Declaring an incident
1. In Slack: `/incident declare sev<1-3> <short title>`. This creates `#inc-<date>-<title>`.
2. Assign an incident lead (usually primary) and a comms lead (SEV1 only).
3. Post updates every 30 minutes, even if nothing changed.

## Who owns what
- auth-service, api-gateway: Platform team
- offers-service: Smart Offers team
- payouts-service: Payments team (payment provider escalations: PayPay partner contact in 1Password, vault `payments-oncall`)

## After the incident
- SEV1 and SEV2 need a postmortem within 5 working days, in `docs/` named `postmortem-<yyyy-mm>-<slug>.md`.
- Log the one-line lesson in the knowledge hub channel so the bot can find it later.
