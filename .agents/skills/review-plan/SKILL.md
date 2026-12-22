---
name: review-plan
description: Runs the reviewer agent on the whole plan in its worktree, adds fix steps for open Important problems and records the review pass. Use it from plan-close after the sync and the wiki update.
---
# review-plan

The rules are in `docs/rulesets/PLAN_RULES.md`, section Plan close. The problem format is in `docs/rulesets/REVIEW_RULES.md`, the project rules in `docs/rulesets/PROJECT_RULES.md`.
Include all deferrals under Risk and the wiki review under Scopes in `docs/rulesets/REVIEW_RULES.md`. With `wiki = "off"`, skip the wiki review. The reviewer reads the pages inside the window of the wiki update, which `plan-close` ends after the review.

## Procedure
1. Check `python -m tools.progress status`. For an interrupted review follow Resume a review in `review-step` and retain the plan round. Otherwise run `python -m tools.plan_close reviewed` in the worktree of the plan. It prints the round, the review revision and the required verdicts. When each fix since the last round changes only documents, it opens no round. Then read the changed lines yourself and write `confirmed` or `re-raised <trigger>` with `check-problem`. In round 1 it first runs the whole suite and each `COMMAND` check of the plan verification, and prints each failing test. It prints the tier of the round, its routing command, the `Plan created:` commit as the start commit, the evidence folder and the dependency sources. Round 1 and a restart also print the security scope. It follows the field `security` of the plan under D1113. Take these values from that output.
2. Run `python -m tools.context prepare --role reviewer --goal "Review <plan>" --base <start commit> --plan` to locate the review inputs. For independent areas run `worker-batch` first. Pass the validated result path as candidate evidence. Follow Review agents in `review-step` for the plan review and any short check.
3. When the tool requires `security`, also run the security review of that section in the same round, with the same review revision for both scopes.
4. Give the reviewer the worktree, the plan folder, the notes of the implementor, the round and the review revision. A test rerun takes `--worktree <worktree>`. Name each test that failed in that run or at the plan merge. Name the printed count of the tests that ran next to the count of the tests that exist. In a later round, reference the previous problem ids and their answers in `problems.md`.
5. Follow Record a verdict in `review-step` for each report. Use `plan` as the target. Record each required scope, also for zero problems, before any fixes.
6. In a later round, write the result of the reviewer for each problem of the round before. Write all confirmed problems with one command: `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed`. Write each re-raised problem with its own command and its trigger: `check-problem <problem> "re-raised <trigger>"`.
7. Leave the answer of a `Pre-existing` problem empty. The main session classifies it by cause at plan close under D906.
8. Start the `implementor` agent with the worktree, the plan folder and the problem ids. It answers each problem and commits each fix.
9. When the round posted an `Important` problem or re-raised a problem, start again at step 1 for the next round, up to the last round.
10. When the last round posted an `Important` problem, run the short check after its fix with the command that `python -m tools.step_close short-check plan` prints. For `tier: none`, check the fixes yourself as in step 1. The reviewer confirms or re-raises each fix and posts nothing new. Write the results with `check-problem` as in step 6. When an `Important` problem is still open, follow the section Open problem.
11. Commit all changes. Run `python -m tools.plan_close review-passed`.

## Open problem
1. Show the user each open problem, also a non-breaking one, with its trigger and its fix. Ask for a fix step or an acceptance with a reason.
2. For an acceptance, follow the section Blocked plan with the choice `accept`.
3. For a fix step, follow the section Fix step.

## Fix step
1. Find the step that the location of the problem belongs to.
2. Run `python -m tools.step_close add-fix <problem> <step>`. If a sentence exceeds 25 words, split it without changing the fix. Run `python -m tools.step_close rewrite-problem <problem> Fix "<text>"` and retry `add-fix` before considering a block.
3. Run `step-run` for the fix step.
4. Start again at step 1 of the procedure.
5. When the tool refuses the fix step, or the fix step has the state `blocked`, follow the section Blocked plan.

## Blocked plan
A block is only for an open `Important` problem. A new step or a changed check runs the skill `plan-replan`.
1. Run `python -m tools.plan_close block`.
2. Show the user the open problems. Ask for one of the three choices: `accept`, `drop` or `stop`.
3. For `accept`, run `python -m tools.plan_close unblock accept --answer "<reason of the user>"`. The plan close reports each accepted problem as a bug.
4. For `drop`, run `python -m tools.plan_close unblock drop <id> --answer "<reason of the user>"`. The plan merge writes the drop to the milestone.
5. For `stop`, run `python -m tools.plan_close stop --answer "<reason of the user>"`. Each item with an open step stays open in the milestone.
6. Continue at step 11 of the procedure.
