---
name: review-step
description: Runs the reviewer agent on the step in progress and writes the posted problems to the problems file of the plan. Use it from step-run after the step has evidence and a commit.
---
# review-step

The problem format is in `docs/rulesets/REVIEW_RULES.md`, the project rules in `docs/rulesets/PROJECT_RULES.md`. The file format is in `docs/rulesets/PLAN_RULES.md`, section Problems file.

## Risk
Follow Risk in `docs/rulesets/REVIEW_RULES.md` before the first round. For any doubt or high risk, add `--full` to `step_close review <step>`.
When the tool prints `deferred to plan review`, return to step 9 of `step-run` for approvals and the step gate. Record no verdict.

## Procedure
1. Check `python -m tools.progress status`. If a round needs recovery, follow the resume procedure below. Otherwise run `python -m tools.step_close review <step>`. It prints the round, the review revision and the required verdicts. It opens a further round after a round that posted an `Important` problem or re-raised a problem. When each fix since the last round changes only documents, it opens no round. Then read the changed lines yourself and write `confirmed` or `re-raised <trigger>` with `check-problem`. It prints the tier of the round, the start commit, the evidence file and the dependency sources. Round 1 and a restart also print the security scope.
2. Take the values from the start or recovery output. Run `python -m tools.context prepare --role reviewer --step <step>` to locate the review inputs. On a broad first review, run `worker-batch` on independent scopes. Give the reviewer the validated result path as candidate evidence.
3. Follow Review agents below for the step review.
4. When the tool requires `security`, also run the security review below in the same round.
5. The reviewer of step 3 gets the plan folder, the step id and the start commit. It also gets the evidence file, the notes of the implementor, the round and the review revision.
6. Name the worktree and any relevant design sections that the plan omits. A test rerun takes `--worktree <worktree>`. Include the test command and duration as evidence when the reviewer cannot read them.
7. In a later round, limit the scope to the new diff and the previous problem ids with their answers in `problems.md`.
8. For a bug step with a mutation run, name the patch of the report. The reviewer checks that the patch breaks the guarded behavior and that the evidence shows its run with `mutation:`.
9. Follow Record a verdict below for each report before any fixes. Use the same review revision for both scopes.
10. In a later round, write the result of the reviewer for each problem of the round before. Write all confirmed problems with one command: `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed`. Write each re-raised problem with its own command and its trigger: `check-problem <problem> "re-raised <trigger>"`. When the reviewer posts the trigger of a re-raised problem again as a new row, write `carried <id of the new row>` instead of `re-raised`.
11. When round 3 posted an `Important` problem, run `python -m tools.step_close short-check <step>` after its fix. For `tier: none`, check the fixes yourself as in step 1. Otherwise follow Review agents for the fixed problems only. Confirm or re-raise each fix without new problems. Write the results with `check-problem` as in step 10.
12. Leave the answer of a `Pre-existing` problem empty. The main session classifies it by cause at plan close under D906.
13. Report the count of problems to the caller.

## Review agents
For each step review, plan review or short check, follow the routing rules D2527 to D2533 in `docs/rulesets/SETUP_RULES.md` with the printed tier as the minimum.
Use `--task review` for deep or high-risk reviews only. Otherwise omit `--task`.
Start each `reviewer` in a fresh context under D2500. Never forward the index.
For a security review, route a separate `reviewer` with `--task security` on the tier `deep`. Give it the start commit and security scope output.

## Record a verdict
1. Process one report at a time. Use the step id or `plan` as the target.
2. Check the report against the round, the review revision and the assigned scope. Verify impact under Procedure in `docs/rulesets/REVIEW_RULES.md` before import. Have the reviewer correct any unsupported block and count. For new needs outside the plan, commit the D803 rows in `extensions.md` before import. After that commit, follow Resume a review to restart the same round under D1017.
3. For a positive count, run `python -m tools.step_close import-problems <target> <round> <file>` on that report. The tool commits the rows and their evidence together. Correct any invalid cell in the file and retry the import.
4. Run `python -m tools.step_close complete-review <target> <round> <revision> <scope> <count>`, also for `0` problems. Use `review` for the step, plan or research report. Use `security` for the separate security report. Use the printed review revision, which stays the same across problem imports.
5. In later rounds, record the checks of earlier problems separately. A short check or a check of document fixes uses only `check-problem`.

## Resume a review
Use `python -m tools.progress status` for the round, revision and missing verdicts. For a restart, run the printed command and review the current revision in the same round.
For a missing verdict, reconcile the imported problems with the report. Repeat missing analysis in that scope. Never infer a zero count from an empty table.
Follow Record a verdict for each missing scope. Keep existing rows. When the reports leave a partial import unclear, resolve the gap before recording the verdict.
For a completed round, resume the checks and answers. Run the gate only after the required fixes and checks.

## Rules
- Never edit the problems file. The write hook refuses it, and the tools write each row and cell.
- Do not answer a problem in this skill. The implementor answers it.
