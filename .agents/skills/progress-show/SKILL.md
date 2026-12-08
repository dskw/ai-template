---
name: progress-show
description: Shows the progress of the open milestone with one feature line and one progress bar per plan. Use it when the user asks for the progress or an overview of the milestone.
tier: light
---
# progress-show

The rules of the plan states and the step states are in `docs/DOCS_CONVENTIONS.md`, sections Plan file and Plan progress file.

## Procedure
1. Run `python -m tools.progress overview --file`. It writes the overview into the temporary folder of the milestones and prints the path of the file.
2. Name the file to the user as a link. Add max three lines of your own.

## Rules
- The tool computes each line. Never compute, retype or change a line, a percentage, a bar or a feature character.
