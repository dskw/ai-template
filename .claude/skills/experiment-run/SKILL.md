---
name: experiment-run
description: List, run, pause or resume a practical trial. Use for an existing experiment or to reproduce a result.
---
# experiment-run

Lifecycle: create, active, paused, active again, then preview cleanup and closed after the checks pass.

1. Run `python -m tools.experiment list`. Read the selected `PROJECT.md`. Stop here for a list.
2. For a pause, record the next action and run `python -m tools.experiment pause ID`. To continue a paused trial run `python -m tools.experiment resume ID`.
3. For a run, check the program and all child processes against the isolation rules D2016 to D2020 in `docs/rulesets/RESEARCH_RULES.md`. Stop and identify each incompatible tool.
4. Run `python -m tools.experiment run ID PROGRAM [ARGS]`. Add `--sandbox ABSOLUTE_PATH` for a verified external launcher. Compare the results against the criteria.
5. Keep useful evidence. Update the findings, limitations, commands and next action. Run `index` and `check`. Commit the document and index together.
