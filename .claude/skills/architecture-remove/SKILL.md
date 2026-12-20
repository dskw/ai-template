---
name: architecture-remove
description: Removes one layer row or one structural dependency from the architecture file after a refactor, when the reviewer agrees that it has no value any more. Use it from plan-close in the close of a refactor plan only.
---
# architecture-remove

The format and the rules of the file are in `docs/rulesets/ARCHITECTURE_RULES.md`, section Architecture file.

## Procedure
1. Work in the main repository, after the merge of the refactor plan. Stop when the plan in close is no refactor plan.
2. Find the `Plan merged:` commit of the plan with `git log`.
3. Start the `reviewer` agent with the scope document review. Give it the row and the diff of the merge commit.
4. The reviewer agrees when the trigger of a dependency cannot occur any more, or when the action happens without work of a step. For a layer row, it agrees when the modules of the row are gone. It names the code that shows this.
5. After an agreement, run `python -m tools.architecture remove <id or name> "<reason>"`. The reason has max 12 words. The tool keeps a layer row that another row names.
6. After a refusal, keep the row. Add the reason of the reviewer as a `Nit` problem of the plan with `python -m tools.step_close add-problem`. Then write the answer `closed intentional <reason>` with `python -m tools.step_close answer-problem`.

## Rules
- A changed dependency is a removal and an add: run `architecture-add` for the new row.
