---
name: plan-replan
description: Changes a running plan or the acceptance of the open milestone with an approved edit, or stops the plan. Use it when a step cannot pass, a step is missing or a check is wrong.
---
# plan-replan

The rules are in `docs/rulesets/PLAN_RULES.md`, section Plan close, and `docs/rulesets/ACCESS_RULES.md`, section Approval records and write protection.

## Procedure
Use it when a step cannot pass, a step is missing or a check is wrong. A block is only for an open `Important` problem.
1. Show the user the cause and the change. Ask for an edit or a stop, and for the reason.
2. For an edit, run `python -m tools.approve <plan> edit --answer "<reason of the user>"` in the worktree. Change `plan.md`, and add the row of each new step with the state `open` to `progress.md`. Change `implementation.md` in the same edit when a row or an id of a step changes. Commit these files in the next commit. The commit check validates them and refuses a change of a complete step.
3. For a changed acceptance, run `python -m tools.approve <milestone> edit --answer "<reason of the user>"` in the main repository, then change and commit the milestone file and `PROGRESS.md`. A done feature stays as it is.
4. For a stop, run `python -m tools.plan_close stop --answer "<reason of the user>"` in the worktree. The plan closes through `plan-close` with its complete steps. Each item with an open step stays open in the milestone.
