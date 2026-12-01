---
name: progress-show
description: Shows the progress of the open milestone with one progress bar per plan. Use it when the user asks for the progress or an overview of the milestone.
tier: light
---
# progress-show

The rules of the plan states and the step states are in `docs/DOCS_CONVENTIONS.md`, sections Plan file and Plan progress file.

## Procedure
1. Run `python -m tools.progress overview`.
2. Print its output to the user in a code block, without a change.

## Rules
- The tool computes each line. Never compute or change a percentage or a bar.
- A bar has ten cells of 10 percent. A filled cell is U+25B0 and an empty cell is U+25B1.
- The percentage counts the complete steps and the steps of a dropped feature or bug. A closed plan gets the mark `(closed)`.
