---
name: progress-show
description: Shows the progress of the open milestone with one feature line and one progress bar per plan. Use it when the user asks for the progress or an overview of the milestone.
tier: light
---
# progress-show

The rules of the plan states and the step states are in `docs/rulesets/PLAN_RULES.md`, sections Plan file and Plan progress file.

## Procedure
1. Run `python -m tools.progress overview`.
2. Show its output to the user unchanged in one code block, so the bars keep their width. Add max three lines of your own.

## Rules
- The tool computes each line. Never compute, retype or change a line, a percentage, a bar or a feature character.
