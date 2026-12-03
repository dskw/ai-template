---
name: review-plan
description: Runs the reviewer agent on the whole plan in its worktree, adds fix steps for open Important problems and records the review pass. Use it from plan-close after the sync and the wiki update.
---
# review-plan

The rules are in `docs/DOCS_CONVENTIONS.md`, section Plan close. The problem format is in `docs/REVIEW.md`.
Before each command with `--answer`, ask the user in the chat and wait for the answer. A request for a change is not its approval. Run that command alone, with no second command.
An agent task holds the goal and its sources, with no implementation step and no test instruction. The rules are in `docs/DOCS_CONVENTIONS.md`, section Agent tasks.

## Procedure
1. Run `python -m tools.plan_close reviewed` in the worktree of the plan. It prints the review round. In round 1 it first runs each `COMMAND` check of the plan verification and prints each failing test.
2. Start the `reviewer` agent in a fresh context with the scope plan review. Round 1 runs on the tier `deep`, a later round on the tier `standard`.
3. In round 1, run `python -m tools.security scope <commit>` with the `Plan created:` commit. When it prints `security review: yes`, also start a `reviewer` agent on the tier `deep` with the scope security review, that commit and that output. Its problems belong to the same round.
4. Give the reviewer of step 2 the plan folder, the notes of the implementor and the round. Name each test that failed in that run or at the plan merge. Name the printed count of the tests that ran next to the count of the tests that exist. Name each check line that the tool prints as added during the plan, with its source, so the review checks each addition. Name the worktree of the plan: a rerun of a test takes `python -m tools.test --worktree <worktree> <name>`. Name the dependency sources: the path that `python -m tools.project source` prints, unless it prints `none`. In a later round, add the problem rows of the round before with their answers.
5. Add one row per posted problem with `python -m tools.step_close add-problem plan <round> <severity> <rule> "<topic>" "<location>" "<trigger>" "<class>" "<fix>"`. Copy the cells of each problem block of the reviewer without a change. When the tool names a broken rule, correct that value and run it again. For a block with an `Evidence:` line, run `python -m tools.step_close add-evidence <problem> <file>` with the named log. For steps of a reproduction, first write them with the observed result into a file in the `tmp/` folder of the plan.
6. In a later round, write the result of the reviewer for each problem of the round before. Write all confirmed problems with one command: `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed`. Write each re-raised problem with its own command and its trigger: `check-problem <problem> "re-raised <trigger>"`.
7. Leave the answer of a `Pre-existing` problem empty. The plan close reports it as a bug.
8. Start the `implementor` agent with the plan folder and the problem rows. It answers each problem and commits each fix.
9. When the round posted an `Important` problem or re-raised a problem, start again at step 1 for the next round, up to round 3.
10. When round 3 posted an `Important` problem, run the short check after its fix on the tier `standard`. The reviewer confirms or re-raises each fix and posts nothing new. Write the results with `check-problem` as in step 6. When an `Important` problem is still open, follow the section Open problem.
11. Commit all changes. Run `python -m tools.plan_close review-passed`.

## Open problem
1. Show the user each open problem, also a non-breaking one, with its trigger and its fix. Ask for a fix step or an acceptance with a reason.
2. For an acceptance, follow the section Blocked plan with the choice `accept`.
3. For a fix step, follow the section Fix step.

## Fix step
1. Find the step that the location of the problem belongs to.
2. Run `python -m tools.step_close add-fix <problem> <step>`.
3. Run `step-run` for the fix step.
4. Start again at step 1 of the procedure.
5. When the tool refuses the fix step, or the fix step has the state `blocked`, follow the section Blocked plan.

## Blocked plan
1. Run `python -m tools.plan_close block`.
2. Show the user the open problems. Ask for one of the three choices: `accept`, `drop` or `replan`.
3. For `accept`, run `python -m tools.plan_close unblock accept --answer "<reason of the user>"`. The plan close reports each accepted problem as a bug.
4. For `drop`, run `python -m tools.plan_close unblock drop <id> --answer "<reason of the user>"`. The plan merge writes the drop to the milestone.
5. For `replan`, run `python -m tools.plan_close unblock replan <id> --answer "<reason of the user>"`.
6. Continue at step 11 of the procedure.
