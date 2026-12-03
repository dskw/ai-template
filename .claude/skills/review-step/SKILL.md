---
name: review-step
description: Runs the reviewer agent on the step in progress and writes the posted problems to the problems file of the plan. Use it from step-run after the step has evidence and a commit.
---
# review-step

The problem format is in `docs/REVIEW.md`. The file format is in `docs/DOCS_CONVENTIONS.md`, section Problems file.
An agent task holds the goal and its sources, with no implementation step and no test instruction. The rules are in `docs/DOCS_CONVENTIONS.md`, section Agent tasks.

## Procedure
1. Run `python -m tools.step_close review <step>`. It prints the review round. It opens a further round after a round that posted an `Important` problem or re-raised a problem. It adds the check lines of the tests that run through the changed files and prints them, and it prints each shared file.
2. Read the start commit of the step from its `step started` record in `problems.md`.
3. Start the `reviewer` agent in a fresh context with the scope step review. Round 1 runs on the tier `deep`, a later round on the tier `standard`.
4. In round 1, run `python -m tools.security scope <start commit>` in the worktree of the plan. When it prints `security review: yes`, also start a `reviewer` agent on the tier `deep` with the scope security review, the start commit and that output. Its problems belong to the same round.
5. The reviewer of step 3 gets the plan folder, the step id and the start commit. It also gets the evidence file, the notes of the implementor and the round. Name the check lines that step 1 added: the reviewer posts a missing check line only for a test outside them.
6. Name the design sections that the step touches, not whole documents. Name the dependency rows of the step, the test command and its duration. Name the worktree of the plan: a rerun of a test takes `python -m tools.test --worktree <worktree> <name>`.
7. Name the dependency sources: the path that `python -m tools.project source` prints, unless it prints `none`.
8. In a later round, give it the new diff only and the problem rows of the round before with their answers.
9. For a bug step with a mutation run, name the patch of the report. The reviewer checks that the patch breaks the guarded behavior and that the evidence shows its run with `mutation:`.
10. Add one row per posted problem with `python -m tools.step_close add-problem <step> <round> <severity> <rule> "<topic>" "<location>" "<trigger>" "<class>" "<fix>"`. Copy the cells of each problem block of the reviewer without a change. The tool gives the next id, validates each cell and commits. When it names a broken rule, correct that value and run it again. For a block with an `Evidence:` line, run `python -m tools.step_close add-evidence <problem> <file>` with the named log. For steps of a reproduction, first write them with the observed result into a file in the `tmp/` folder of the plan.
11. In a later round, write the result of the reviewer for each problem of the round before. Write all confirmed problems with one command: `python -m tools.step_close check-problem <problem> [<problem> ...] confirmed`. Write each re-raised problem with its own command and its trigger: `check-problem <problem> "re-raised <trigger>"`. When the reviewer posts the trigger of a re-raised problem again as a new row, write `carried <id of the new row>` instead of `re-raised`.
12. When round 3 posted an `Important` problem, run the short check after its fix. Start the reviewer on the tier `standard` with the fixed problems only. It confirms or re-raises each fix and posts nothing new. Write the results with `check-problem` as in step 11.
13. Leave the answer of a `Pre-existing` problem empty. The plan close reports it as a bug.
14. Report the count of problems to the caller.

## Rules
- Never edit the problems file. The write hook refuses it, and the tools write each row and cell.
- Do not answer a problem in this skill. The implementor answers it.
