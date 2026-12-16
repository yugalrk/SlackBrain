# BI support guide

How to get help when a report, dataset or flow is broken.

## Where to ask
Post in `#data-bi-hub`. Include the report or flow name, what you expected and what you see,
and a screenshot of the error or the refresh history.

## Severity
| Level | Meaning | Response |
|---|---|---|
| P1 | A certified exec or finance report is down or wrong, or month-end close is blocked | Page BI on-call, response within 30 min during working hours |
| P2 | A report or flow is broken but there is a workaround | Same working day |
| P3 | Questions, small fixes, new requests | Added to the backlog, reviewed weekly |

## Who to contact
- **BI on-call** (weekly rotation, Slack handle `@bi-oncall`): reports, semantic models, refreshes, Power Automate flows.
- **Data platform team** (`#data-platform`): nightly loads, warehouse tables, late or missing source data.
- **IT service desk**: the gateway server `gw-bi-prod`, service account passwords, licences.

For a P1, page `@bi-oncall` in `#data-bi-hub` and say it is P1. If there's no answer within 30 minutes, call the BI lead.

## Month-end freeze
No changes to certified models or reports in the first 3 working days of the month, except P1 fixes approved by the BI lead.
