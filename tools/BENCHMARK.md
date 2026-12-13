# Local execution benchmark

Use `python -m tools.benchmark report` for a local summary of `agent-runs.jsonl`. Supply a path to inspect a separate log.
The report groups observed values and counts missing measurements. A model mismatch can reflect a provider alias or an override.
Older logs can attribute a request to the wrong agent. A stop measures lifecycle only. The batch merge validates replies separately.
Keep all trial data in ignored temporary folders. Omit private paths, transcripts and secrets.
These commands read local files and print to standard output. They never call a model, start workers, contact a service or change bindings.
The benchmark gate applies only to tuning. Never require a benchmark to continue project work.

## Trial procedure

1. Run `python -m tools.benchmark cases` to read the 30 prompts and evaluator checks from the task table.
2. Select one provider for the pair. Change exactly one setting between baseline A and candidate B. Choose `profile`, `model` or `strategy`.
3. Use a disposable checkout per case. Pin the same starting commit for both runs of each case. Never introduce faults in live projects.
4. Prepare the fixtures and evaluation procedure once. Record their identity under `controls`. Keep the evaluator independent of the session under test.
5. Generate two blank JSONL files. The following PowerShell example uses the current commit. Use a fresh folder for each pair.

```powershell
$folder = New-Item -ItemType Directory -Path docs/milestones/tmp/trial-01 -ErrorAction Stop
$revision = git rev-parse HEAD
python -m tools.benchmark template $revision codex balanced standard | Set-Content -Encoding ascii "$folder/A.jsonl"
python -m tools.benchmark template $revision codex fast standard | Set-Content -Encoding ascii "$folder/B.jsonl"
```

6. Supply only the prompt and fixture to a fresh session per case. Alternate the order of A and B to reduce order effects.
7. Record actual measurements in each row. Count the entire session, including retries, tools, workers, queue time and final verification.
8. Check the result against the acceptance check and all mandatory gates. Record failures, including unrelated changes and skipped checks.
9. Run the same follow-up checks for escaped defects on both sides. Leave unknown values as `null`.
10. Inspect both trials before a tuning decision. Repeat the pair independently before adopting a change. Retain the existing settings if the results disagree.

```powershell
python -m tools.benchmark validate "$folder/A.jsonl"
python -m tools.benchmark validate "$folder/B.jsonl"
python -m tools.benchmark compare "$folder/A.jsonl" "$folder/B.jsonl"
python -m tools.benchmark gate "$folder/A.jsonl" "$folder/B.jsonl"
python -m tools.benchmark recommend "$folder/A.jsonl" "$folder/B.jsonl"
```

```mermaid
flowchart TD
    scope[Fix cases and controls] --> pair[Measure A and B in fresh sessions]
    pair --> same{Complete matched trials?}
    same -->|no| stop[Withhold recommendation]
    same -->|yes| quality{Both clean and no regression?}
    quality -->|no| stop
    quality -->|yes| gain{Lower resource total?}
    gain -->|no| stop
    gain -->|yes| repeat[Repeat independently before a decision]
```

## Trial fields

`template CHECKOUT PROVIDER PROFILE [STRATEGY]` emits one row per task. It leaves observations empty. Use UTF-8 without a byte order mark.
Use labels of 1 to 128 ASCII letters, digits or characters from `._:/@+-`. Keep each row within 64 KiB.

| Field | Value |
|---|---|
| `task`, `checkout` | Unique case ID and full lowercase Git commit hash. Adjust the hash for each case with a separate fixture commit. |
| `provider`, `profile` | Names from [Routing](PROVIDER.md#routing). Use one configuration per file. |
| `model` | Observed model label. For multiple tiers use an identifier for the exact observed set. Never infer observations from requested bindings. |
| `strategy` | Label for the execution procedure, such as `standard` or `bounded-context`. |
| `controls` | Stable label for the same fixture set, prompts, tests, evaluator, client version, hardware, pricing and token accounting procedure. |
| `passed` | Boolean result from the independent evaluator. A missing result cannot pass. |
| `verified` | Boolean that confirms completion of all required checks with unchanged scope. A failed check can still run to completion. |
| `retries`, `elapsed_ms` | Number of additional attempts and total wall time in milliseconds. |
| `escaped_defects` | Number of defects the follow-up evaluation found after initial acceptance. |
| `tokens`, `premium_tokens` | Total input and output tokens and the subset on premium models. Count cached input once. Fix the premium model list before either run. |
| `cost_usd` | Observed provider charges in USD. Use zero only for a known zero charge. |
| `workers` | For local trials, record the observed maximum simultaneous execution slots, including the main session. Only one slot qualifies. |

Use nonnegative integers below 2^63 for counts and time. Cost also accepts finite decimal numbers in this range.
Keep `premium_tokens` within `tokens`. Never sum incomplete worker logs as a session total.

### Local Kilo

Use `template CHECKOUT kilo local standard` and `template CHECKOUT kilo local bounded-context` for a local strategy comparison.
Follow [Local inference and GPU jobs](PROVIDER.md#local-inference-and-gpu-jobs) before the sessions. Verify the pinned Strata service and loaded Qwen weights independently.
Record the same versioned Qwen name in both files, such as `Qwen3-8B`. The Strata alias alone gives no model evidence.
Run sequentially with one model. Stop if the service or model changes. Never send local work to a cloud provider.
Record zero premium tokens only when the verified run used no premium model. Unknown cost still blocks a recommendation.
The tool checks recorded fields. It cannot verify the running service, the original sessions or evaluator independence.

## Decisions

- `validate` checks all 30 cases and returns nonzero for invalid, incomplete or unverified records. Inspect `failed` and `defects` separately.
- `compare` accepts historical subsets and short checkout labels. It requires the same case IDs and matching checkouts. It makes no tuning decision.
- `pairs` shows each checkout, results in A and B order, and changes per task. All deltas use B minus A.
- A missing value makes its paired delta and total delta `null`. Historical sums with `missing` above zero cover known values only.
- `gate` requires complete records, matching provider and controls, and exactly one changed setting. Both trials must pass every case and report no escaped defects.
- An increase in total retries, elapsed time, total tokens, premium tokens or cost blocks tuning. Review per-case changes even when totals pass.
- `recommend` uses the same gate. Both commands return nonzero for a blocked decision. A tie gives no reason to switch.
- A lower resource total with no regression identifies a setting to repeat. Apply binding decisions separately through `project-update` with user approval.
- `selftest` uses temporary fixtures to check the tool. Its results provide no measurements of provider performance.

## Fixtures

Use the same isolated setup revision for exploration, design and documentation cases. Keep evaluation notes outside the session.
Prepare bug diagnosis cases with sanitized examples of the condition in the prompt. Include the relevant local records, manifest or lock.
Use offline service responses for endpoint cases. Never give a case access to live services or credentials.
Give implementation and test cases a writable disposable branch. Run the affected setup selftests independently after each result.
For each review case, prepare a separate disposable diff that contains only the named defect. Keep a clean copy for comparison.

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
