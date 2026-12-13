---
name: review-step
description: Runs the reviewer agent on the step in progress and writes the posted problems to the problems file of the plan. Use it from step-run after the step has evidence and a commit.
---
# review-step

The problem format is in `docs/REVIEW.md`, the project rules in `docs/PROJECT_RULES.md`. The file format is in `docs/DOCS_CONVENTIONS.md`, section Problems file.

## Procedure
1. Check `python -m tools.progress status`. If a round needs recovery, follow the resume procedure below. Otherwise run `python -m tools.step_close review <step>`. It prints the review round. It opens a further round after a round that posted an `Important` problem or re-raised a problem. When each fix since the last round changes only documents, it opens no round. Then read the changed lines yourself and write `confirmed` or `re-raised <trigger>` with `check-problem`. It prints the tier of the round, the start commit, the evidence file and the dependency sources. In round 1 it also prints the security scope of the start commit.
2. Take the values from the start or recovery output. On a broad first review, run `worker-batch` on independent scopes. Give the reviewer the validated result path as candidate evidence.
3. Start the `reviewer` agent in a fresh context with the scope step review, on the printed tier. Use the current provider and tier in the routing request of `tools/PROVIDER.md`.
4. When round 1 prints `security review: yes`, also start a `reviewer` agent on the tier `deep` with the scope security review, the start commit and that scope output. Its problems belong to the same round.
5. The reviewer of step 3 gets the plan folder, the step id and the start commit. It also gets the evidence file, the notes of the implementor and the round.
6. Name the design sections that the step touches, not whole documents. Name the test command and its duration. Name the worktree of the plan: a rerun of a test names it with `--worktree`.
7. In a later round, give it the new diff only and the problem rows of the round before with their answers.
8. For a bug step with a mutation run, name the patch of the report. The reviewer checks that the patch breaks the guarded behavior and that the evidence shows its run with `mutation:`.
9. Import the problems file that each reviewer names with `python -m tools.step_close import-problems <step> <round> <file>`. The tool gives each block the next id, validates each cell, copies the evidence of each `Evidence:` line and commits all rows at once. When it names a broken cell with its block, correct that value in the file and run it again. Check a corrected value with `python -m tools.docs_lint text "<text>" --kind <problem-cell, topic or sentence>`.
10. In a later round, write the result of the reviewer for each problem of the round before. Write all confirmed problems with one command: `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed`. Write each re-raised problem with its own command and its trigger: `check-problem <problem> "re-raised <trigger>"`. When the reviewer posts the trigger of a re-raised problem again as a new row, write `carried <id of the new row>` instead of `re-raised`.
11. When round 3 posted an `Important` problem, run the short check after its fix. Run `python -m tools.step_close short-check <step>` and start the reviewer on the printed tier with the fixed problems only. For `tier: none`, check the fixes yourself as in step 1. It confirms or re-raises each fix and posts nothing new. Write the results with `check-problem` as in step 10.
12. Leave the answer of a `Pre-existing` problem empty. The plan close reports it as a bug or a setup finding.
13. Report the count of problems to the caller.

## Resume a review
Keep the open round. Compare imported rows, answers and checks with the current diff. Use available reports as hints only.
Repeat missing analysis in that round. Recheck the security scope when applicable. Never import an existing problem twice.
An empty table cannot prove a completed review. When evidence cannot resolve a partial write, report the gap before advancing.

## Rules
- Never edit the problems file. The write hook refuses it, and the tools write each row and cell.
- Do not answer a problem in this skill. The implementor answers it.
