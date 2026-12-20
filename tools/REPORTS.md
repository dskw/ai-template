# Reports and local measurements

Open `docs/reviews/milestone-performance-report.html` in a browser. The page includes its data and works offline.
The page explains its columns, colours and missing measurements in its Legend section.

| Path | Content |
|---|---|
| `docs/reviews/NAME.html` | One page per report. The project owns it, and a setup upgrade leaves it in place. |
| `docs/reviews/NAME/` | Data of the page, for example `index.json` and `M001.json`. Omit it when the page needs no data. |

## Recurring report

Each milestone close captures the measurements before the temporary logs disappear and commits the page, the index and the new snapshot.
Run `python -m tools.reports milestone` to build or refresh the page. Commit the generated files together.
The command keeps existing snapshots, fills gaps from the archives and skips drafts, open milestones and one-off pages.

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

## Agent usage

Run `python -m tools.benchmark report [PATH]` for a local summary of `agent-runs.jsonl`.
Older logs can attribute a request to the wrong agent. A model mismatch can reflect an alias or override.
Run `python -m tools.benchmark selftest` to check reporting and Codex observations offline.

## Codex observations

Run `python -m tools.benchmark observe FILE` on a JSON array or JSONL file of Codex App Server notifications up to 16 MiB. Add `--thread ID` for several threads.
Use a fresh thread per run, because a resumed thread includes earlier usage. The stop hook also reads these notifications.

| Field | Rule |
|---|---|
| `thread/tokenUsage/updated` | Supplies the latest cumulative `total` of one thread. It wins over transcript totals. Never add snapshots together. |
| `input`, `output`, `tokens` | `input` excludes `cache_read`. `output` includes `reasoning_output`. `tokens` counts both subsets once. Claude totals include cache writes. |
| `account/rateLimits/updated` | Describes account windows that other sessions affect. Never convert window percentages to task charges. |
| `usage_source`, `rate_limits_source` | Identify the observations independently. A missing observation stays `null`. |

## Review statistics

Run `python -m tools.review_yield` for archived review counts, fixed Important problems by round and later bug counts.
Run `python -m tools.review_yield models` for run labels, model usage and problem causes.
Never attribute later bugs to one review strategy from these totals. Preserve all mandatory reviews and security checks.

## One-off reports

```text
python -m tools.reports one-off "Milestone comparison"
python -m tools.reports one-off "Review Notes" --text docs/reviews-notes.txt
```

The first command freezes the current milestone comparison. `--text` makes a page from a UTF-8 text file in the project.
The filename is `YYYYMMDD-HHMM-Title.html` in local time. An existing filename stops the command.
Review a text page for private information before you commit or share it.
