---
name: step-retry
description: Decides an Important problem of a step that is open after the last review round, with an acceptance of the user or a new attempt. Use it from step-run when a problem stays open after the last round.
---
# step-retry

The rules are in `docs/rulesets/PLAN_RULES.md`, section Step execution.

## Procedure
1. Show the user each open problem, also a non-breaking one, with its trigger and its fix. Ask for a new approach or an acceptance with a reason.
2. For an acceptance, run `python -m tools.step_close unblock <step> --answer "<reason of the user>"` and close the step. The plan close reports each accepted problem as a bug.
3. For a new approach, run `python -m tools.step_close revert <step>`. The revert keeps the commits outside the step.
4. Keep each new step text within 40 words and each sentence within 25 words. Show the user the old and new texts. After approval, run `python -m tools.step_close set-text <step> "<text>" --answer yes` alone. It takes each step that is not complete.
5. When the new approach needs a refactor first, add the refactor feature in the main repository with `python -m tools.progress add-feature`, then run `python -m tools.plan_close sync` in the worktree. After the approval of the user, run `python -m tools.step_close insert-refactor <feature> "<text>" "<verification>" --answer yes`. The refactor step stands before the open steps and runs first.
6. Continue at step 4 of the procedure of `step-run` with the task of a new attempt and the open problems.
7. When the second attempt fails, run `python -m tools.step_close block <step>`. Show the user the open problems and ask how to continue.
8. Run `python -m tools.step_close unblock <step> --answer "<answer of the user>"`. Continue as the user decided.
