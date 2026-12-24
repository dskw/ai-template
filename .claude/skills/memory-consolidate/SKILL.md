---
name: memory-consolidate
description: Reviews memory entries, then confirms, rewrites, merges or deletes them. Use it at each plan close before the plan review, and when the memory lint reports the index over its limit.
---
# memory-consolidate

The limits are in `docs/rulesets/MEMORY_RULES.md`, section Local memory.

## Procedure
1. Run `python -m tools.memory_lint --strict`. It lists each stale entry and each entry that is past its end.
2. Delete each entry that is past its end.
3. Review each entry whose `source` is the closing plan and each stale entry.
4. Decide for each entry: confirm, rewrite or delete.
5. Delete an entry that the code or a ruleset file now shows.
6. Find each entry without `valid-until` that fits row 3 of the routing table of the section Memory in `AGENTS.md`. Propose it to the user as a row of Work rules in `docs/rulesets/PROJECT_RULES.md`. After the approval, write the row and delete the entry.
7. Merge entries that overlap into one entry.
8. Remove narrative from an entry. Keep the fact.
9. For a confirmed or rewritten entry, set `modified` to the date and the time of now.
10. When the index is over its limit, merge or delete entries until it fits.
11. Run `python -m tools.memory_index`.
12. Run `python -m tools.memory_lint --strict`. Fix each item that it names.
