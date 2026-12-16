# Runbook: Power Automate flow failures

Open the flow → **Run history** (kept for 28 days). Open the failed run and find the first red step.

## Flow did not run at all
1. Check the flow is turned **on**.
2. Check the trigger matches what actually happens. For example, the SharePoint trigger
   *When a file is created (properties only)* does not fire when someone replaces an existing file.
   Use *When a file is created or modified* for uploads that overwrite.
3. For scheduled flows, check the time zone on the Recurrence trigger.

## "Unauthorized", "connection expired" or "invalid connection"
The connection behind a step no longer works, usually because its owner left or changed their password.
1. Open **Data → Connections** and find the broken one.
2. Recreate it with the service account `svc-automate` (DEC-006), not a personal account.
3. Update every step that used the old connection, then resubmit the failed run.

## "429 Too Many Requests" (throttling)
The flow is calling an API too fast, often from an *Apply to each* loop running in parallel.
1. In the loop's **Settings**, turn on **Concurrency control** and lower the degree of parallelism (start with 1).
2. The default retry policy is usually enough after that; add a short Delay only if it still happens.

## Flow ran but did the wrong thing
- Check each step's inputs and outputs in the run history; expressions often fail on empty values.
- Use `coalesce()` for values that can be empty.

## Who owns which flow
Shared flows are listed in the `Data & BI` environment. Ask in `#data-bi-hub` if the owner is unclear.
