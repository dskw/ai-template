# Local execution benchmark

Use `python -m tools.benchmark report` for a local summary of `agent-runs.jsonl`. Supply a path to inspect a separate log.
The report counts statuses, observed models, usage sources, rate limit snapshots and missing measurements. A model mismatch can reflect an alias or override.
Older logs can attribute a request to the wrong agent. A stop measures lifecycle only. The batch merge validates replies separately.
The report derives missing Claude totals only when `input`, `output`, `cache_read` and `cache_write` all contain valid counts.
Keep all trial data in ignored temporary folders. Omit private paths, transcripts and secrets.
The commands in `tools.benchmark` read local files and print to standard output.
Only `tools.benchmark_run` and `tools.benchmark_series` with `--execute` call a model.
The benchmark gate applies only to tuning. Never require a benchmark to continue project work.

## Codex observations

Run `python -m tools.benchmark observe FILE` on a local JSON array or JSONL file of Codex App Server notifications up to 16 MiB.
For multiple threads, add `--thread ID`. Use a fresh thread per run. A resumed thread includes earlier usage.
The command prints counters without storing the events. The stop hook also reads notifications in the agent's JSONL file when available.

- `thread/tokenUsage/updated` supplies the latest cumulative `total` for one thread. It takes precedence over transcript totals. Never add snapshots together.
- `input` excludes `cache_read`. `output` includes `reasoning_output`. `tokens` counts both subsets once. Claude totals include cache writes.
- `account/rateLimits/updated` describes account windows. Other sessions can affect them. Never convert window percentages to task charges or quota usage.
- `usage_source` and `rate_limits_source` identify observations independently. Missing observations stay `null`.

## Historical project tasks

Use `project` for local tasks from one project. Use the separate 30 setup cases below to compare setup procedures.
The evaluator selects the tasks before either trial. Keep the case list, expected results and trial files outside each session.

```mermaid
flowchart TD
    select[Select independent tasks from local history] --> pin[Pin inputs before each solution]
    pin --> measure[Run A and B on identical inputs]
    measure --> check[Score both results and check for escaped defects]
    check --> repeat{At least five tasks and two independent pairs?}
    repeat -->|no| pilot[Keep the baseline and report a pilot]
    repeat -->|yes| clean{Every pair passes quality and time checks?}
    clean -->|no| keep[Keep the baseline]
    clean -->|yes| consider[Review the evidence with the user]
```

1. Select a task type and a fixed period. Take consecutive independent cases that represent that work. Include difficult cases and failures.
2. Read archived plans and local Git history as the evaluator. Record a neutral task ID and the original request for each case.
3. Use `git rev-parse SOLUTION^1` for a single solution commit. For multiple commits, select the parent of the first change.
4. Check that the input lacks the answer. For review tasks, include the original diff before the review or fix.
5. Prepare identical excerpts with `git show BEFORE:PATH` or export a disposable tree with `git archive --output=case.tar BEFORE`.
6. Exclude Git history, later reports, acceptance answers, hidden tests and credentials. Give each fresh session only its request and inputs.
7. Fix the grading criteria and follow-up checks in advance. Use one `controls` label for this case list and the controls in Trial fields.
8. Alternate the order of A and B between tasks. Keep the same side as A in each report. Repeat with fresh sessions in reverse order.
9. Score each result independently of its configuration. Include mandatory checks, retries and verification in task time. Keep every failure in the report.
10. Run the same separate follow-up checks for both sides. Count missed defects against the hidden cases or independent review. Use `null` without follow-up.

Run `python -m tools.review_yield` in the project for archived review counts, fixed Important problems by round and later bug counts.
Use `python -m tools.review_yield models` to inspect available run labels, model usage and problem causes.
Use these counts to select a question for a trial. Differences in task difficulty and missing records can affect them.
Never attribute later bugs to one review strategy from these totals. Preserve all mandatory reviews and security checks.

### Project records

Write one JSONL row per task per file. Follow Trial fields below with these additions. This example shows one subscription observation.

```json
{"task":"case-1","checkout":"0123456789abcdef0123456789abcdef01234567","provider":"codex","profile":"balanced","billing":"subscription","model":"model-a","effort":"medium","workers":1,"strategy":"standard","controls":"history-v1","run":"pilot-A","passed":true,"verified":true,"retries":0,"elapsed_ms":12500,"tokens":3100,"escaped_defects":null}
```

- Give each file a unique `run` label. Use a single configuration per file. Keep the same case IDs and starting commits across all files.
- Hold provider, profile, billing, controls and observed `effort` constant. Omit `goal`. Change one of `model`, `workers` or review `strategy` between A and B.
- Record peak concurrent workers within the routing limit. Use 1 for sequential work. Keep the same local model for local trials.
- Record positive time and measured token counts. Leave unknown token counts at `null`. Subscription cost, premium tokens and quota remain optional.
- Set `verified` for completed initial checks. Score their outcome under `passed`. Record follow-up results separately under `escaped_defects`.

```powershell
python -m tools.benchmark project A.jsonl B.jsonl
python -m tools.benchmark project A.jsonl B.jsonl A2.jsonl B2.jsonl
```

The command returns zero for a valid report, including a pilot. Inspect `blocked`, `recommendation` and the task deltas in each round.
Treat a trial as a pilot until you have at least five tasks and two independent pairs. These counts give no statistical guarantee.
Each pair must pass all checks on both sides with complete measurements and zero escaped defects.
The candidate must avoid additional retries on every task and higher total metered cost.
It must reduce total time and finish faster on a majority of tasks in each pair.
Review outliers, token and quota increases, and measurement noise before a decision. A label cannot prove independence or prevent answer disclosure.
Apply any approved change separately. The command never changes settings.

## Isolated benchmark runner

Use `tools.benchmark_run` only for an experiment that the user requests. The first adapter supports Claude Code with a Max subscription.
It starts a fresh CLI process for each prompt in a separate empty directory. It sends only the prompt and a fixed instruction.
The model has no tools, chat history or checkout. Use short approved excerpts. Exclude secrets, private paths and unrelated code.
A checkout ID identifies the source of the excerpt. The runner does not fetch it.

Keep the suite and results under an ignored `docs/milestones/tmp/` or `docs/research/tmp/` folder.
Use one UTF-8 JSON file with a unique task name and a full starting commit per case.
The following example illustrates the format. Replace its example commit and prompt before a trial.

```json
{"cases":[{"task":"rank","checkout":"0123456789abcdef0123456789abcdef01234567","prompt":"Return only the third item in sorted([7,3,9]).","expected":"9"}]}
```

For worker trials replace `prompt` and `expected` with `parts`, a list of independent objects with those two fields.
Give each case at least as many distinct prompts as the larger worker count.
Each side solves the same prompts. The timer includes login checks per prompt, startup and all waves in that case.
The worker count measures overlapping calls to the adapter. Network requests can overlap for less time.

### Run a comparison

Verify the path and version of the trusted Claude executable. The VS Code extension can include a different version.
Check the plan and extra usage settings first. Disable paid extra usage in the account if you need a hard spending limit.
The adapter checks the first-party Max login, rejects API overrides and stops on a missing or adverse rate or overage signal.
That signal arrives after a request. Each run consumes subscription capacity.

```powershell
$cli = (Get-Command claude.exe).Source
& $cli --version
$base = "docs/milestones/tmp"
python -m tools.benchmark_run "$base/cases.json" "$base/models" --cli $cli --effort medium --max-calls 20
```

Check the case count, call limit and settings in the preview. Append `--execute` to send the prompts.
The defaults compare Sonnet with Haiku in two pairs. The runner alternates order by task and reverses the order on the second pair.
For a worker comparison use a separate output folder and the following options with a multipart suite.

```text
--model-a haiku --model-b haiku --workers-a 1 --workers-b 4 --effort medium --max-calls 80
```

Use a new folder for each run. Keep incomplete runs separate. Never combine partial runs with a repeat.
The runner compares each reply with the expected text after it trims whitespace. One mismatch fails the case.
The manifest records the suite digest, controls and CLI version. The raw file contains private answers and measurements.
Use `blind.jsonl` for independent follow-up checks, then match the random IDs with `raw.jsonl` and record verified defect counts in copies of the trial files.
Without follow-up, leave `escaped_defects` at `null`. A CLI default or requested effort without an observation blocks tuning.
Use one set of matching files to create the report.

```powershell
$run = "$base/models"
python -m tools.tuning "$run/A.jsonl" "$run/B.jsonl" "$run/A2.jsonl" "$run/B2.jsonl"
```

Run `python -m tools.benchmark_run selftest` for offline checks with no provider requests.

### Price and subscription usage

For a subscription, compare quality, elapsed time and allowance use for verified work.
Report API list prices separately. Different models and token categories can have different prices.
A larger token count alone cannot identify the more expensive model.

| Field | What it measures |
|---|---|
| `list_usd` | The CLI estimate at API list prices. A subscription can cover this usage. |
| `cost_usd` | Actual metered cost in USD, when available. Use `null` for a subscription without a measured charge. |
| `quota_units` | Provider units for a specific task, only when the provider supplies them |
| `allowance` | Snapshots of account usage across the five-hour and seven-day windows after responses |

The cost per accepted result divides the list price of all attempts by the number of verified passes without escaped defects.
Include failed attempts in the numerator. Incomplete prices or follow-up checks can leave this ratio unknown.
The runner also saves input, output, cache read and cache write counts when available.
The five-minute and one-hour counts describe the cache writes. Never add them to the total a second time.

Keep the original batch and order fields when you grade a copy of the trial results.
Each allowance window holds a used percentage and a reset time. Read the change in percentage points.
The first reading follows the first response. The change excludes any usage before that reading.
Parallel calls can share a reading. Other sessions on the account can affect the same limits.
Never sum the readings or assign the account change to one model in an interleaved comparison.
An unchanged reading can hide usage below the display precision. A reset or missing reading can prevent a comparison.

For plan details see [Claude usage limits](https://support.claude.com/en/articles/11647753-how-do-usage-and-length-limits-work).
See [Claude API pricing](https://platform.claude.com/docs/en/about-claude/pricing) for separate rates by token category.

### Run one model in isolation

Use `tools.benchmark_series` for one model and one prompt per case. Use the same suite format as above.
Use a fresh output folder for each model and suite. Give each open-ended prompt an expected value
that starts with `DEFERRED-`. The runner leaves its outcome unknown until a separate check.

For Pi, use the trusted portable 1.10.0 launcher. Set `$pi` to its absolute path (`pi.cmd` on Windows).
Close any open Pi session. Keep the broker job queue idle.
The launcher pins the Strata model. Omit `--model` and `--effort`.
The runner checks the portable profile and verifies the model and serving capacity before and after each call.
It sends only the prompt over standard input from an empty directory. It disables session storage, context files, skills, extensions, MCP and tools.
It counts the final assistant usage once. Pi includes reasoning in output tokens.

```powershell
python -m tools.benchmark_series "$folder/cases.json" "$folder/local" --provider pi --cli $pi --repeats 2 --max-calls 12
```

For a separate Codex session, use Codex CLI 0.177.4 with a ChatGPT login.
Choose `gpt-6-luna` or `gpt-6.2-sol` and set effort to `medium` or `high`.
Read the weekly and five-hour windows before and after each batch with
`python -m tools.benchmark_codex --cli $codex`. The command starts no model turn.
A missing window appears as `null`. Compare percentages only when the reset time stays the same.
The manifest records the request. The results only record model and effort when the CLI confirms them.

```powershell
python -m tools.benchmark_series "$folder/cases.json" "$folder/luna" --provider codex --cli $codex --model gpt-6-luna --effort high --repeats 2 --max-calls 12
```

Check the preview and budget before adding `--execute`. Each prompt starts a new process.
The runner allows one series in a checkout at a time. Keep other checkouts and clients off the local slot.
After an interruption, preview with `--resume` and the original settings. Count the interrupted call
against the budget. Raise `--max-calls` only within the approved budget. Add `--execute` to continue.
The runner keeps completed replies and stops on a change to the suite or CLI identity.

Check the shuffled `blind.jsonl` against a fixed rubric before joining grades to `raw.jsonl` by ID.
Pool answers across series first if the grader must be blind to the model. Inspect returned code before
testing it in isolation. Keep prompts, replies, grades and account snapshots private.
Report quality and elapsed time per accepted result. Record account use before and after each batch
where available. Other sessions can move the same weekly meter. Leave missing charges and limits unknown.
Local inference uses no cloud allowance. Estimate power cost only with a measured energy input and tariff.
A series describes one configuration. It cannot change routing defaults.

## Workflow tuning

Use the [milestone report](REPORTS.md) to choose one question. Test that question with the project records above.
Run this command from the project root. Keep the trial files in an ignored project folder.

```text
python -m tools.tuning docs/milestones/tmp/A.jsonl docs/milestones/tmp/B.jsonl
```

Append further pairs in A and B order. The command writes a [one-off report](REPORTS.md) and leaves the configuration unchanged.
A successful command means that the page exists. Read the verdict and the blockers before acting.
The page uses case numbers in the order of the first A file. It omits task names, run labels, controls and checkout IDs.
Check model and strategy labels for private information before sharing the page.

| Question | What to compare | Decision boundary |
|---|---|---|
| Would more workers help? | Time for identical independent tasks, including coordination and retries | Stay within the provider limit. Keep Pi sequential. |
| Would a specialist help? | A recurring class of verified misses with and without the specialist | Check new failures and the cost of coordination. |
| Can a different review strategy help? | Time and escaped defects on matched changes | Keep mandatory reviews and security checks. |
| Would automation or guidance help? | Repeated manual actions, idle time or search time for the same tasks | Verify the specific saving with separate observations. |
| Should routing change? | The same roles and effort on unseen cases | Repeat on held-out tasks before proposing a default. |

Keep providers separate. A comparison supports only the setting and workload it tested.
Record any missing follow-up checks. Defer a choice when a pilot lacks evidence.
Use the normal project binding procedure for a change that the user approves.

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

`template CHECKOUT PROVIDER PROFILE [STRATEGY] [--billing metered|subscription] [--goal GOAL]` emits one row per task. Use UTF-8 without a byte order mark.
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
| `quota_units` | Optional usage attributable to the task. Fix the unit and measurement method in `controls`. |
| `billing`, `goal` | Match both fields across trials. Omitted billing means `metered`. |
| `workers` | For local trials, record the observed maximum simultaneous execution slots, including the main session. Only one slot qualifies. |

Use nonnegative integers below 2^63 for counts and time. Cost and quota also accept finite decimal numbers in this range.
Keep `premium_tokens` within `tokens`. Never sum incomplete worker logs as a session total.

### Subscription trials

Add `--billing subscription` to both template commands. Record elapsed time and total tokens.
Keep unavailable cost, premium tokens and quota units at `null`. The summary lists these gaps under `unknown_optional`.
The candidate profile selects the goal unless both templates specify `--goal`. Review increased totals in `tradeoffs` and check subscription limits before repeating.

| Candidate profile | Goal | Improvement for a repeat | Allowed increase |
|---|---|---|---|
| fast | speed | Less elapsed time | Tokens, premium tokens or quota |
| economy | economy | Fewer tokens, premium tokens or quota units | Elapsed time |
| quality | quality | Fewer retries | None |
| balanced | balanced | Lower resource total | None |

### Local Pi

Use `template CHECKOUT pi local standard` and `template CHECKOUT pi local bounded-context` for a local strategy comparison.
Follow [Pi with Strata](PROVIDER.md#pi-with-strata) before the sessions. Verify the pinned Strata service and loaded Qwen weights independently.
Record the exact model name from Strata in both files. Leave `effort` at `null` for Pi.
Run sequentially with one model. Stop if the service or model changes. Never send local work to a cloud provider.
Record zero premium tokens only when the verified run used no premium model. Unknown cost still blocks a recommendation.
The tool checks recorded fields. It cannot verify the running service, the original sessions or evaluator independence.

## Decisions

- `validate` checks all 30 cases and returns nonzero for invalid, incomplete or unverified records. Inspect `failed` and `defects` separately.
- `compare` accepts historical subsets and short checkout labels. It requires the same case IDs and matching checkouts. It makes no tuning decision.
- `pairs` shows each checkout, results in A and B order, and changes per task. All deltas use B minus A.
- A missing value makes its paired delta and total delta `null`. Historical sums with `missing` above zero cover known values only.
- `gate` requires complete records, matching provider and controls, and exactly one changed setting. Both trials must pass every case and report no escaped defects.
- Higher retries or measured resource totals block tuning except for the subscription tradeoffs above. Review individual cases too.
- Metered trials default to `balanced`. An explicit `economy` goal targets lower cost in USD. All metered goals require cost and premium tokens.
- `recommend` uses the same gate. Both commands return nonzero for a blocked decision. A tie gives no reason to switch.
- Repeat only for a primary improvement. Apply binding decisions separately through `project-update` with user approval.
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
| D2 | Document local Pi prerequisites. | Include model pins, service identity and exclusive GPU use. |
