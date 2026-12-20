---
name: review-step
description: Runs the reviewer agent on the step in progress and writes the posted problems to the problems file of the plan. Use it from step-run after the step has evidence and a commit.
---
# review-step

The problem format is in `docs/rulesets/REVIEW_RULES.md`, the project rules in `docs/rulesets/PROJECT_RULES.md`. The file format is in `docs/rulesets/PLAN_RULES.md`, section Problems file.

## Risk
Follow Risk in `docs/rulesets/REVIEW_RULES.md` before the first round.
When the tool prints `deferred to plan review`, return to step 9 of `step-run`. Record no verdict.

## Procedure
1. Check `python -m tools.progress status`. For a round that needs recovery, follow Resume a review below. Otherwise run `python -m tools.step_close review <step>`.
   When it opens no round after document-only fixes, read the changed lines and write `confirmed` or `re-raised <trigger>` with `check-problem`.
2. Run `python -m tools.context prepare --role reviewer --step <step>` to locate the review inputs. On a broad first review, run `worker-batch` on independent scopes and give the reviewer the validated result path as candidate evidence.
3. Follow Review agents below for the step review.
4. When the tool requires `security`, also run the security review below in the same round.
5. Give the reviewer of step 3 the plan folder, the step id and the start commit. Add the evidence file, the notes of the implementor, the round and the review revision.
6. Name the worktree and any relevant design sections that the plan omits. A test rerun takes `--worktree <worktree>`. Include the test command and duration when the reviewer cannot read them.
7. In a later round, limit the scope to the new diff and the previous problem ids with their answers in `problems.md`.
8. For a bug step with a mutation run, name the patch of the report. The reviewer checks that it breaks the guarded behavior and that the evidence shows its run with `mutation:`.
9. Follow Record a verdict below for each report before any fixes, with the same review revision for both scopes.
10. In a later round, write the result for each problem of the round before. Use `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed` for all confirmed problems and one command per problem for `"re-raised <trigger>"`.
11. When the reviewer posts the trigger of a re-raised problem again as a new row, write `carried <id of the new row>` instead of `re-raised`.
12. When the last round posted an `Important` problem, run `python -m tools.step_close short-check <step>` after its fix and request the reviewer with the command that it prints. For `tier: none`, check the fixes yourself as in step 1. Otherwise follow Review agents for the fixed problems only and write the results as in step 10.
13. Leave the answer of a `Pre-existing` problem empty, as D906 assigns it to the main session. Report the count of problems to the caller.

## Review agents
For each step review, plan review or short check, follow the routing rules D2527 to D2536 and D2550 in `docs/rulesets/SETUP_RULES.md`.
Request the reviewer with the printed `python -m tools.routing review <step|plan>` command. Add `--short-check` for a short check. Never re-enter the tier or pass `--task review`.
Start each `reviewer` in a fresh context under D2500.
For a security review, run the printed command with `--scope security` for a separate `reviewer` on the tier `deep`. Give it the start commit and security scope output.

## Record a verdict
1. Process one report at a time. Use the step id or `plan` as the target.
2. Check the report against the round, the review revision and the assigned scope. Verify impact under Procedure in `docs/rulesets/REVIEW_RULES.md` before import. Have the reviewer correct any unsupported block and count.
3. For new needs outside the plan, commit the D803 rows in `extensions.md` before import. Then follow Resume a review to restart the same round under D1017.
4. For a positive count, run `python -m tools.step_close import-problems <target> <round> <file>`. Correct any invalid cell in the file and retry.
5. Run `python -m tools.step_close complete-review <target> <round> <revision> <scope> <count>`, also for `0` problems. Use scope `review` for the step, plan or research report and `security` for the security report.
6. Record the checks of earlier problems with `check-problem` only.

## Resume a review
Use `python -m tools.progress status` for the round, revision and missing verdicts. For a restart, run the printed command and review the current revision in the same round.
For a missing verdict, reconcile the imported problems with the report and repeat the missing analysis. Never infer a zero count from an empty table.
Follow Record a verdict for each missing scope. Keep existing rows and resolve an unclear partial import first.
For a completed round, resume the checks and answers. Run the gate only after the required fixes and checks.

## Rules
- Never edit the problems file.
- Do not answer a problem in this skill. The implementor answers it.
