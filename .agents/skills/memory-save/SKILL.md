---
name: memory-save
description: Creates or updates one memory entry and rebuilds the memory index. Use it when the routing table of the section Memory in `AGENTS.md` names a memory as the destination.
---
# memory-save

The entry format and the limits are in `docs/rulesets/MEMORY_RULES.md`, section Local memory. The routing table of the section Memory in `AGENTS.md` decides what a memory is.

## Procedure
1. In the worktree of a plan, do not write the entry. Add the fact as a row with the prefix `Memory:` to `extensions.md` of the plan and stop. The plan close saves it.
2. Set the type of the fact: `user`, `feedback`, `project`, `reference` or `permission`. Set `readers` to the readers that must follow it, as D2309 names them.
3. Route the fact with the routing table. When a row before the memory rows fits, reject the fact, name the destination of that row to the user and stop.
4. Reject a fact of the last row and name its reason.
5. Search `docs/MEMORY.md` for an entry on the same subject. Update that entry. Do not add a duplicate.
6. Write the entry file in `docs/memories/` with the name pattern `MEM-[NAME].md`.
7. Set `source` to the id of the plan that gave the fact, or to `user`.
8. Set `modified` to the date and the time of now, in the form `YYYY-MM-DD HH:MM`.
9. When the fact holds only for a time, a plan or a milestone, set `valid-until` to one of the forms of the section Local memory. Leave it out when the fact has no end. A permission always has an end: ask the user for it.
10. Write the title as the index summary. Write one fact in the body.
11. Run `python -m tools.memory_index`.
12. Run `python -m tools.memory_lint`. Fix each item that it names.

## Confirm an entry
To confirm an entry without a change of its text, set `modified` to the date and the time of now and run steps 11 and 12.
