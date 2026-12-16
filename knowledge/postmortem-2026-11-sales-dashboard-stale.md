# Postmortem: Sales dashboard showed stale data (2026-11-12 to 2026-11-14)

**Severity:** P1 (exec dashboard wrong during the weekly sales review)
**Duration:** about 2 days

## What happened
From 12 Nov the Sales dashboard kept showing the numbers from 11 Nov. Nobody noticed until the
weekly sales review on 14 Nov, when the regional numbers did not match the CRM.

## Cause
IT rotated the password of the service account `svc-pbi-gateway` on 12 Nov as part of routine
rotation. The Data & BI team was not on the notification list. The Sales model's scheduled refresh
then failed with *"The credentials provided for the SQL source are invalid"*.
Power BI only emailed the failure to the model owner, who was on leave. The report itself gave no
sign that its data was old.

## Fix
Updated the password under the Sales model's **Settings → Data source credentials** and under the
gateway data source on `gw-bi-prod`. Ran a manual refresh at 10:20 on 14 Nov. Checked the Orders and
Finance models, which use the same gateway data source, and refreshed them too.

## Action items
| # | Action | Owner | Status |
|---|---|---|---|
| 1 | Add the Data & BI team to IT's rotation notices for `svc-pbi-gateway` and `svc-automate` | BI lead | Done |
| 2 | Add a "Data last refreshed" card to every certified report | BI developers | Done |
| 3 | Power Automate flow that posts to `#data-bi-hub` when any refresh in `BI - Prod` fails | BI developers | **Open** |
| 4 | Send refresh failure emails to a shared mailbox, not one person | BI lead | **Open** |

## Lessons
- A failed refresh does not break a report; it silently shows old data. Make data age visible.
- Shared credentials need a shared owner (see DEC-006).
