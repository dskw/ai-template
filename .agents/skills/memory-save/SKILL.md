---
name: memory-save
description: Creates or updates one memory entry and rebuilds the memory index. Use it when the user corrects the agent, confirms an approach that is not obvious, makes a decision that the code does not show, or when the agent finds an environment fact.
---
# memory-save

The entry format and the limits are in `docs/rulesets/MEMORY_RULES.md`, section Local memory. The rules on what to save are in `AGENTS.md`.

## Procedure
1. In the worktree of a plan, do not write the entry. Add the fact as a row with the prefix `Memory:` to `extensions.md` of the plan and stop. The plan close saves it.
2. Set the type of the fact: `user`, `feedback`, `project` or `reference`. Set `readers` to the readers that must follow it, as D2309 names them.
3. Reject the fact when the code shows it or when a ruleset file states it.
4. Reject progress, status, architecture, file paths and bug fixes.
5. Search `docs/MEMORY.md` for an entry on the same subject. Update that entry. Do not add a duplicate.
6. Write the entry file in `docs/memories/` with the name pattern `MEM-[NAME].md`.
7. Set `source` to the id of the plan that gave the fact, or to `user`.
8. Set `modified` to the date and the time of now, in the form `YYYY-MM-DD HH:MM`.
9. When the fact holds only for a time, a plan or a milestone, set `valid-until` to one of the forms of the section Local memory. Leave it out when the fact has no end.
10. Write the title as the index summary. Write one fact in the body.
11. Run `python -m tools.memory_index`.
12. Run `python -m tools.memory_lint`. Fix each item that it names.

## Confirm an entry
To confirm an entry without a change of its text, set `modified` to the date and the time of now and run steps 11 and 12.
