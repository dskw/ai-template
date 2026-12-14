# Reports and local measurements

Open `docs/reviews/milestone-performance-report.html` in a browser.
The page includes the data it displays. It works offline when you open it directly.

## File layout

Keep one HTML page per report in `docs/reviews/`.
Use the name of the page without `.html` for its data folder. Omit the folder when the page needs no separate data.

```text
docs/reviews/
    20261213-1430-Review-Notes.html
    milestone-performance-report.html
    milestone-performance-report/
        index.json
        M001.json
        M002.json
```

The project owns the pages and data. A setup upgrade leaves them in place.

## Recurring report

Both normal and early milestone closure capture the measurements before the temporary logs disappear.
The archive commit includes the page, the index and the new snapshot.
The index lists the snapshot filenames in order of closure date, then milestone ID.

Run this command from the project root to build the report for the first time or refresh its page.

```text
python -m tools.reports milestone
```

The command uses existing snapshots for closed milestones. It fills gaps from the archives.
It skips drafts and open milestones. It does not change one-off pages.
Review and commit the generated files together when you run this command outside milestone closure.

```mermaid
flowchart TD
    Start[Close milestone or refresh report] --> History[Read closed milestones]
    History --> Stored{Snapshot exists?}
    Stored -->|Yes| Keep[Keep recorded measurements]
    Stored -->|No| Build[Read archived plans and available measurements]
    Keep --> Index[Build the ordered index]
    Build --> Index
    Index --> Page[Write one offline HTML page]
```

## Reading the results

Select a milestone and an earlier one for comparison. Change the chart metric to inspect the history.
Read the counts next to a rate. A small number of reviews can make a single finding look like a large change.

| Measure | Interpretation |
|---|---|
| Features and steps | Features with state `done` and completed steps in closed plans |
| Reviews with findings | Review rounds with at least one problem divided by review rounds of that type. A deferral adds no review. |
| Important fixes | Important problems with a fix across step and plan reviews |
| Bugs fixed | Distinct bugs in the completed work of fix plans |
| Tokens | Sum of reported token counts across measured agent runs |
| Agent time | Sum of reported run durations. Parallel runs can overlap. |
| Step time | Mean elapsed time from the first recorded start to closure, including pauses and retries |
| Feature time | Mean elapsed time from the earliest step start to the last step closure for a completed feature. All its completed steps need timing data. |
| First pass | Completed steps with a recorded start and no revert divided by completed steps with a recorded start. A review fix can still count as a first pass. |
| Retries | Step reverts in those attempts |
| Findings by round | Important and Nit findings in each recorded step or plan review round |
| Interventions | Recorded decisions such as approvals, rejections, unblocks, changes and drops. This count excludes unrecorded conversations. |
| Later defects | Bugs reported during this milestone that link to a completed feature in an earlier archived milestone. Missing links or history leave the count unknown. |
| Context | Selected rule bytes and available rule bytes across successful step context requests. These counts exclude prompts and model output. |

The step and context tools record IDs, timestamps and byte counts in ignored milestone logs.
They do not require a provider usage API. A subscription can leave token counts unknown.
Agent details group measured runs by provider and role. Check how many runs supplied each counter.
Older snapshots stay unchanged. The page labels details it reconstructs from archived records.
Elapsed times include time away from the project. Overlapping features can share time.

A large milestone may have more fixes because it contains more work.
The review rate alone cannot establish a change in quality.
The report groups agent measurements by plan ID and excludes parked trials.
Missing logs leave usage unknown. Check the coverage counts before comparing totals.

## Agent usage

Use `python -m tools.benchmark report` for a local summary of `agent-runs.jsonl`. Supply a path to inspect a separate log.
The report counts statuses, observed models, usage sources, rate limit snapshots and missing measurements. A model mismatch can reflect an alias or override.
Older logs can attribute a request to the wrong agent. A stop measures lifecycle only. The batch merge validates replies separately.
The report derives missing Claude totals only when `input`, `output`, `cache_read` and `cache_write` all contain valid counts.
Run `python -m tools.benchmark selftest` to check reporting and Codex observations offline.

## Codex observations

Run `python -m tools.benchmark observe FILE` on a local JSON array or JSONL file of Codex App Server notifications up to 16 MiB.
For multiple threads, add `--thread ID`. Use a fresh thread per run. A resumed thread includes earlier usage.
The command prints counters without storing the events. The stop hook also reads notifications in the agent's JSONL file when available.

- `thread/tokenUsage/updated` supplies the latest cumulative `total` for one thread. It takes precedence over transcript totals. Never add snapshots together.
- `input` excludes `cache_read`. `output` includes `reasoning_output`. `tokens` counts both subsets once. Claude totals include cache writes.
- `account/rateLimits/updated` describes account windows. Other sessions can affect them. Never convert window percentages to task charges or quota usage.
- `usage_source` and `rate_limits_source` identify observations independently. Missing observations stay `null`.

## Review statistics

Run `python -m tools.review_yield` in the project for archived review counts, fixed Important problems by round and later bug counts.
Use `python -m tools.review_yield models` to inspect available run labels, model usage and problem causes.
Differences in task difficulty and missing records can affect them.
Never attribute later bugs to one review strategy from these totals. Preserve all mandatory reviews and security checks.

## One-off reports

Use a title to freeze the current milestone comparison. Add `--text` to make a page from a UTF-8 text file in the project.

```text
python -m tools.reports one-off "Milestone comparison"
python -m tools.reports one-off "Review Notes" --text docs/reviews-notes.txt
```

The filename uses local time and the title in `YYYYMMDD-HHMM-Title.html` format.
Spaces become hyphens. An existing filename stops the command. Choose another title or wait for the next minute.
The text page displays the input as plain text. Review the content for private information before committing or sharing it.
