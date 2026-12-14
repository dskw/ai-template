---
name: experiment-run
description: List, run, pause or resume a practical trial. Use for an existing experiment or to reproduce a result.
---
# experiment-run

1. Run `python -m tools.experiment list`. Read `tools/EXPERIMENTS.md` and the selected `PROJECT.md`. Stop here for a list.
2. For a pause, record the next action and run `python -m tools.experiment pause ID`. To continue a paused trial run `python -m tools.experiment resume ID`.
3. For a run, check the program and all child processes against Isolation in the guide. Stop and identify each incompatible tool.
4. Run `python -m tools.experiment run ID PROGRAM [ARGS]` with the controls from the guide. Compare the results against the criteria.
5. Keep useful evidence. Update the findings, limitations, commands and next action. Save the document and index together.
