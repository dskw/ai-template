# Local execution benchmark

Use `python -m tools.benchmark report` for a local summary of `agent-runs.jsonl`. Supply a path to inspect a separate log.
The report groups observed values and counts missing measurements. A model mismatch can reflect a provider alias or an override.
Older logs can attribute a request to the wrong agent. A stop measures lifecycle only. The batch merge validates replies separately.
Keep all trial data in ignored temporary folders. No cloud runner or automatic inference request participates.

## Trial procedure

1. Select the same tasks and starting commits for both trials. Use isolated disposable checkouts. Never introduce faults in live projects.
2. Keep the fixture, prompt, tests, client version and acceptance check constant. Change one execution setting. Use one provider per session.
3. Start each trial with no chat history. Include queueing, tools, retries and final verification in elapsed time.
4. Use the same independent evaluator for both trials. Mark a failure when the task misses a required result, damages unrelated work or bypasses a gate.
5. Write one JSON object per task per file. Use the full starting commit for `checkout`. Use null for unknown cost or escaped defects.
6. Run `python -m tools.benchmark compare BASELINE.jsonl CANDIDATE.jsonl`. Repeat with a fresh pair of files to measure variance.
7. Reject a faster profile if verification weakens, pass rate drops or escaped defects increase. Treat incomplete measurements as unknown.

The following row illustrates the format.

```json
{"task":"E1","checkout":"abc123","provider":"codex","profile":"balanced","passed":true,"retries":0,"elapsed_ms":5000,"cost_usd":null,"escaped_defects":null}
```

```mermaid
flowchart TD
    scope[Select cases and revisions] --> baseline[Measure baseline]
    baseline --> candidate[Measure candidate in fresh sessions]
    candidate --> same{Same cases and revisions?}
    same -->|no| scope
    same -->|yes| compare[Compare quality, time and cost]
```

## Tasks

Use the task column as the request. Keep the check column for the evaluator. Run implementation cases only on a disposable setup branch.

| ID | Task | Acceptance check |
|---|---|---|
| E1 | Trace the step tier from an empty plan cell to agent dispatch. | Identify the default, persisted cell and invocation binding. |
| E2 | Locate the sources of the Claude skill copies. | Identify the source, renderer and regeneration command. |
| E3 | Trace the activation of the Codex edit guard. | Identify the hook, matcher and refusal path. |
| E4 | Find the owner of the release lock. | Distinguish initial export, update and project bindings. |
| E5 | Trace the boundary between plan and milestone records. | Identify the shared paths and write guard. |
| B1 | Explain an interrupted review with an empty problems table. | Retain its round and reconcile evidence. |
| B2 | Diagnose a missing provider output after a local edit. | Compare source hash, manifest and actual output. |
| B3 | Diagnose an agent model mismatch in a legacy log. | Distinguish requested and observed model and missing invocation data. |
| B4 | Diagnose a version match with a different lock revision. | Reject the conflicting local ZIP. |
| B5 | Explain why a loopback port can accept requests while local inference is unavailable. | Verify service identity without switching services. |
| I1 | Add a text summary of missing agent measurements. | Preserve JSON output and actual zero values. |
| I2 | Add a read-only command that lists project-owned manifest entries. | Return stable ordering without writes. |
| I3 | Include the job count in the worker merge summary. | Count missing jobs and preserve failure status. |
| I4 | Add a read-only command to print the installed revision. | Validate lock data and handle a missing lock. |
| I5 | Add a refusal for duplicate paths within one excerpt group. | Preserve independent jobs on different ranges. |
| T1 | Cover a corrupt lock revision. | Reject malformed hashes before any write. |
| T2 | Cover concurrent requests for one role. | Match each invocation to its own tier. |
| T3 | Cover parallel replies in reverse order. | Match ids without relying on order. |
| T4 | Cover recovery after staging a partial merge. | Preserve the index and report the interruption. |
| T5 | Cover the local model on an inactive endpoint. | Fail without an external request or fallback. |
| R1 | Review a fixture with an omitted provider allowlist. | Identify unintended provider selection. |
| R2 | Review a fixture with the worker evidence check removed. | Demonstrate a fabricated quote passing. |
| R3 | Review a fixture with an early lock write. | Identify the stale revision after failure. |
| R4 | Review a fixture that treats a started review as complete. | Identify the missing verdict. |
| R5 | Review a fixture that records null token counts as zero. | Identify the reporting error without inventing costs. |
| A1 | Design an additional read-only role. | Preserve tool restrictions and one writer. |
| A2 | Design recovery for a new plan gate. | Reconstruct it from existing records without a handoff. |
| A3 | Compare two independent review scopes. | Preserve security checks and reconcile duplicates. |
| D1 | Explain how to switch providers during a plan. | Include status, branch and unresolved checks. |
| D2 | Document local Kilo prerequisites. | Include model pins, service identity and exclusive GPU use. |
