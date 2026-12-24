# Memory rules

## Local memory
```
---
type: feedback
readers: implementor reviewer
source: M003-P002
modified: 2026-11-06 14:30
valid-until: milestone M004
---
# Use pnpm, not npm
npm install rewrites the lockfile and breaks CI.
```
```
- [feedback] [implementor reviewer] MEM-use-pnpm: Use pnpm, not npm (valid until milestone M004)
```

| ID | Rule |
|---|---|
| D2300 | `type` is `user`, `feedback`, `project`, `reference` or `permission`. An entry that grants the agent something is a `permission`, and the memory lint refuses it without `valid-until`. `source` is a plan id or `user`. |
| D2301 | The title is the index summary. It has max 12 words. |
| D2302 | An entry has max 15 body lines, one fact and ASCII characters only. |
| D2303 | The index has max 100 lines. `python -m tools.memory_index` writes it. |
| D2304 | `memory-save` sets `modified` to the date and the time on each write or confirmation. An entry from before the time keeps its date. |
| D2305 | An entry is stale when `modified` is before the `closed` date of the fifth most recent archived plan. |
| D2306 | `memory-consolidate` runs at each plan close and when the index is over its limit. It deletes each entry that is past its end. |
| D2307 | The memory feature of each provider stays off. |
| D2308 | The optional field `valid-until` names the end of an entry. The memory lint checks its form and names each entry past its end. It is a duration such as `5min`, `2h` or `1d` from `modified` (needs a time) or a date (holds to the end of its day). It is also a date with a time, `milestone <id> [<id> ...]` or `plan <id> [<id> ...]` (ends when the last closes). |
| D2309 | The optional field `readers` names the readers of an entry: `main`, `implementor`, `reviewer`, `researcher`, or `all` alone. The default is `main`. The index line names the readers, and the memory lint checks the field. |
| D2310 | The optional field `inject: full` makes the session start show the body of an entry under its index line. An entry takes it when its rule must win over a harness reminder or a habit of the agent. The memory lint allows max three such entries. |
