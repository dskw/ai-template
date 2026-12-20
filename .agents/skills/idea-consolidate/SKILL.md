---
name: idea-consolidate
description: Preview and apply merges and order changes in the ideas file. Use when the user asks to consolidate or reorder ideas.
---
# idea-consolidate

Work in the main repository under Ideas file in `docs/rulesets/MILESTONE_RULES.md`.

1. Read `docs/IDEAS.md`. Run `python -m tools.ideas consolidate` to see which ids and positions must stay.
2. Group only duplicates with compatible requirements. Put the id to keep first in each group. Leave uncertain matches separate.
3. Preview with `python -m tools.ideas consolidate --merge <keep> <id> ... --order <id> ...`.
   Repeat `--merge` for each group. For `--order`, list every remaining id once in the requested order. Omit either option when unnecessary.
4. Compare the preview with the original rows. Check every distinct requirement, the order and the references.
   Leave a group separate if the combined text changes its meaning or exceeds the word limit.
5. Show the merges and order changes. Repeat the preview command with the printed `--apply <token>` to commit them.
   If the preview changes, check the new preview first.
