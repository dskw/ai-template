---
name: review-pattern
description: Adds, changes or removes one failure pattern of the review rules, in the generic section or in the section of the project. Use it for a tuning change of the plan close and when the user asks for a change of a review pattern.
---
# review-pattern

The review rules and both pattern tables are in `docs/REVIEW.md`, sections Failure patterns and Project patterns. The tuning rules are in `docs/DOCS_CONVENTIONS.md`, section Tuning.

## Procedure
1. Work in the main repository. Read both pattern tables of `docs/REVIEW.md`.
2. Choose the section of the pattern. A pattern that names content of the project goes to `Project patterns`: an entity, a mechanic, an asset or a part of the stack. Each other pattern goes to `Failure patterns`.
3. For a project topic that a system of the project triggers, weigh `dependency-add` first. A dependency row replaces the pattern when its validation can catch the failure.
4. For an add, search both tables for a pattern of the same failure. Change that pattern instead of adding a second one.
5. Write the pattern as one sentence that names the failure, not the fix. It has max 25 words and names no plan, problem or bug id and no date. Check it with `python -m tools.docs_lint text "<text>" --kind sentence`.
6. For a change, keep the failure that the pattern names. A pattern of another failure is a removal and an add.
7. For a removal, name the reason: the tuning rule of a closed pattern, a mechanism that no longer exists, or a decision of the user.
8. Show the user the section, the old row and the new row. Ask for the approval. A tuning change that the user approved at the plan close needs no second question.
9. Write the row into its table. Run `python -m tools.check docs/REVIEW.md` and fix each item that it names.
10. Commit `docs/REVIEW.md` with a message that names the action and the section.
11. For an added, changed or removed row of `Failure patterns`, add a setup finding to `docs/ai-setup-adjustments.md`, so the other copies of the setup get the change.

## Rules
- A row of `Project patterns` never goes into another copy of the setup.
- The reviewer checks both tables alike. Never move a generic pattern to `Project patterns` to keep it out of a copy.
- One run changes one row. Run the skill again for a further row.
