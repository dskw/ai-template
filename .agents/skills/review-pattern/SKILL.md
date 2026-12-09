---
name: review-pattern
description: Adds, changes or removes one failure pattern of the review rules, in the generic section or in the section of the project. Use it for a tuning change of the plan close and when the user asks for a change of a review pattern.
---
# review-pattern

The failure patterns are in `docs/REVIEW.md`, the project patterns in `docs/PROJECT_RULES.md`, section Review patterns. The tuning rules are in `docs/DOCS_CONVENTIONS.md`, section Tuning.

## Procedure
1. Work in the main repository. Read both pattern tables.
2. Choose the section of the pattern. A pattern that names content of the project goes to `Review patterns` of `docs/PROJECT_RULES.md`: an entity, a mechanic, an asset or a part of the stack. Each other pattern goes to `Failure patterns` through a finding.
3. For a project topic that a system of the project triggers, weigh `architecture-add` first. A dependency row replaces the pattern when its validation can catch the failure.
4. For an add, search both tables for a pattern of the same failure. Change that pattern instead of adding a second one.
5. Write the pattern as one sentence that names the failure, not the fix. It has max 25 words and names no plan, problem or bug id and no date. Check it with `python -m tools.docs_lint text "<text>" --kind sentence`.
6. For a change, keep the failure that the pattern names. A pattern of another failure is a removal and an add.
7. For a removal, name the reason: the tuning rule of a closed pattern, a mechanism that no longer exists, or a decision of the user.
8. Show the user the section, the old row and the new row. Ask for the approval. A tuning change that the user approved at the plan close needs no second question.
9. Write a project pattern into its table. Run `python -m tools.check docs/PROJECT_RULES.md` and fix each item that it names.
10. Commit `docs/PROJECT_RULES.md` with a message that names the action.
11. For a row of `Failure patterns`, add a setup finding to `docs/ai-setup-adjustments.md` instead of a write. Each copy of the setup gets the change.

## Rules
- A row of `Review patterns` never goes into another copy of the setup.
- The reviewer checks both tables alike. Never move a generic pattern to `Review patterns` to keep it out of a copy.
- One run changes one row. Run the skill again for a further row.
