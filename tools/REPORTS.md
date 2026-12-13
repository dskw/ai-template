# HTML reports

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
Use [matched trials](BENCHMARK.md) to evaluate a model or workflow change.

## One-off reports

For paired [workflow trials](BENCHMARK.md), `python -m tools.tuning A.jsonl B.jsonl` writes `YYYYMMDD-HHMM-Workflow-Tuning.html`.
The page compares both configurations, shows gaps in the evidence and suggests the next checks.

Use a title to freeze the current milestone comparison. Add `--text` to make a page from a UTF-8 text file in the project.

```text
python -m tools.reports one-off "Milestone comparison"
python -m tools.reports one-off "Review Notes" --text docs/reviews-notes.txt
```

The filename uses local time and the title in `YYYYMMDD-HHMM-Title.html` format.
Spaces become hyphens. An existing filename stops the command. Choose another title or wait for the next minute.
The text page displays the input as plain text. Review the content for private information before committing or sharing it.
