---
name: plan-create
description: Writes a plan folder with steps and verification for open features, for a list of bugs or for a refactor, then creates the worktree of the plan. Use it in the main repository when a feature or a bug has no active plan.
tier: standard
---
# plan-create

The format and the rules of a plan file are in `docs/rulesets/PLAN_RULES.md`, section Plan file, and `docs/rulesets/MILESTONE_RULES.md`, section Bugs. The rules of the architecture file are in `docs/rulesets/ARCHITECTURE_RULES.md`.

## Procedure
1. Run `python -m tools.progress status` in the main repository. Stop when no milestone is open, or when each open feature and each bug has an active plan.
2. Read the acceptance of each open feature and bug. Check command bindings and the package bindings of manual checks under D2916 and D2929. Use `project-update` for missing bindings before the first plan starts, also for a plan of one part of the feature.
3. Choose the ids of the plan under the rules of the section Ids.
4. Choose a short name in lower case with hyphens.
5. Run `python -m tools.plan_create start <feature|fix|refactor> <name>`. It creates the draft folder.
6. Run `python -m tools.context prepare --role main --goal "<goal of the selected ids>"` to locate sources. Read the milestone file, `docs/design/`, `docs/ARCHITECTURE.md` and the code that the ids touch. Check `python -m tools.routing capabilities --provider NAME --free-slots N` before splitting independent questions with `worker-batch`.
7. Check related results with `python -m tools.experiment list`. For each feature that builds on a closed experiment, read `Adoption` in its `PROJECT.md`. Plan the listed ports and adaptations under D2015. Check each id against the section Research. Run `research-run` first when the cut of the steps depends on the answer.
8. Write the ids into the field `features` or `bugs` of `plan.md`. Then write `implementation.md` in the plan folder under D3100 to D3109, before the steps.
9. Read `docs/rulesets/TEST_RULES.md`. Write the step rows. Each step names its id, a text, one verification check and the ids of `implementation.md` in `Implements`. Keep each step within 40 words and each sentence within 25 words. The steps of one feature share the test of that feature. Use `light` for mechanical edits with a decisive check. Use `standard` for bounded implementation. Use `deep` for complex, ambiguous or high-risk work. D624 supplies the default when uncertain.
10. Cut each step as one increment that the user can see. The verification must pass after that step alone. A plan of a tool with several outputs names them in the field `outputs`. Its first step defines their data model under D625 and D626.
11. Compare each step with the `Trigger` column of the dependency rows of the architecture file. Write the id of each row that the step meets into its `Dependencies` cell, or `none`. The validation of a named row goes into the `Verification` section only. The check of the step stays the test of its feature.
12. When a step adds one more instance of a type, check it against AR002. When the instance would repeat knowledge of the type in another place, stop and tell the user that a refactor comes first.
13. Write the checks of the plan into the `Verification` section, one check per list line. List the checks of the steps and the validation of each named dependency that is a check.
14. For a fix plan, continue at step 16. Run `python -m tools.plan_create reviewed`. Follow the routing rules D2527 to D2536 in `docs/rulesets/SETUP_RULES.md` without `--task`. Start a fresh `reviewer` on the tier `standard` for document review with the path of `plan.md`. Include `implementation.md`, the test rules, architecture rules and dependencies in the scope. Keep the context index out of the task.
15. Fix each problem in the draft. When the review posted an `Important` problem, run step 14 again for the answers and the changed lines only, up to three reviews. Follow the section Document review of `docs/rulesets/RESEARCH_RULES.md`.
16. Run `python -m tools.plan_create commit`. Fix each item that it names and run it again. It creates the branch and the worktree of the plan and prints the folder.
17. Tell the user the folder of the worktree. With lead teams, continue with `team-run`. Otherwise a session that works in that folder runs the steps of the plan.

## Ids
- Feature plan: take the features with the state `open` or `in progress` that no active plan holds, in id order, unless the user names different features. A feature of the type `refactor` that they need can join the plan. Its steps come first.
- Refactor plan: take features of the type `refactor` only.
- Refactor step: each verification is an existing test of the code that the step changes. A step that adds the first instance of the structure of its feature verifies with the new test of the feature acceptance.
- Plans that run at the same time change different parts of the code. Tell the user when a new plan changes the same files as an active plan.
- Fix plan on user request: take the bug ids that the user names. Do not pick bugs yourself.
- Bugfix phase: take all open bugs that no active plan holds. Tell the user the list before you write the plan, so the user can drop bugs first.
- A plan can implement one part of a feature when the feature is too large for one plan.

## Research
An id needs research when one of these triggers holds:
- It depends on a behavior of a library, a platform or a tool that the code does not use yet.
- It has two or more approaches, and the choice changes the cut of the steps.
- Nobody knows whether its acceptance check can pass.

When the cut of the steps depends on the answer, run `research-run` before you write the steps. Write the steps from its recommendation and name the research id in the step text.
When only the detail of the id depends on the answer, write a research step as its first step. The step text is the question. Its verification is `COMMAND research_check passes` and its `Dependencies` cell is `none`.
A research file that answers the question already replaces both.
A refactor plan that changes a part with 20 or more callers needs a research with a spike, under the section Spike of `research-run`.
When a step rests on a fact that the research marks as `read`, its text says so.

## Open problems of an earlier plan
Search the archived plans of each id for problems with the answer `user replan`. Write each of them into the step text of the step that solves it.

## Fix plan steps
For a fix plan, write the steps as `FIX.md` beside this file names it.
