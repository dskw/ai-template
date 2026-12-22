---
name: milestone-close
description: Runs the acceptance checks of the open milestone and closes it, or closes it early and moves the open features and bugs to a new milestone. Use it when the status prints that the milestone has no open feature and no bug, or when the user asks for a premature close.
---
# milestone-close

The rules are in `docs/rulesets/MILESTONE_RULES.md`, section Milestone close, and `docs/rulesets/PLAN_RULES.md`, section Gates, the project rules in `docs/rulesets/PROJECT_RULES.md`.

## Procedure
1. Run `python -m tools.progress status`. Stop when a plan is active.
2. Run `python -m tools.test`, the whole suite. For each failure, run `bug-report`, stop the close and create a fix plan with `plan-create`.
3. Follow the section Milestone review, then the section Security review.
4. Run `python -m tools.milestone_close check`.
5. For a manual check, follow Evaluation and Package in `step-manual`. Ask the user with the package path that the tool prints, and pass the answer as the check tool prints. Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds, as D308 of `docs/rulesets/MILESTONE_RULES.md` names it.
6. Run `python -m tools.licenses`. Add the row of each item that it lists to `docs/LICENSES.md` and commit it. Ask the user when the license answers of the bindings forbid the license.
7. Ask the user to close the package. Run `python -m tools.milestone_close`. The gate runs the configured dependency audit before release, even with no manifest change. Run `python -m tools.security audit-status` for the audit states. Fix each item that the gate names and run it again. The tool writes the version and the changelog entry from the done features and the fixed bugs.
8. When the tool lists files with a merge conflict, resolve them and run `git add`.
9. Run `python -m tools.check` and `python -m tools.test`. Then run `python -m tools.milestone_close` one more time.
10. When the status prints a draft milestone, follow the section Next draft.

## Performance report
Both close commands update `docs/reviews/milestone-performance-report.html` and its data folder.
Include the page path in the close summary. See `tools/REPORTS.md` for comparisons and missing measurements.

## Milestone review
Run it in the close, and at any time on user request.
1. Without an active plan, run `python -m tools.wiki_write open review`. With `wiki = "off"` it prints one line and opens no window. When it asks for the answer of the user, ask the user and run it alone with `--answer <yes|no>`. Start the `reviewer` agent with the scope milestone review. Give it the design sections of the milestone, its research files and the problems files of all its plans. Run `python -m tools.wiki_write close` after its report, when a window opened.
2. Give it the list of changed files of `git diff --name-only <main branch>...HEAD`, not the diff itself.
3. Show the user each `Important` problem. Run `bug-report` for it, or add a refactor feature with `python -m tools.progress add-feature`, as the user decides.
4. Run `python -m tools.milestone_close reviewed`. The milestone gate needs this record.
5. When the review added a bug or a feature, stop the close and create a plan with `plan-create`.

## Security review
1. Run `python -m tools.milestone_close security`. When it prints `security review: no`, skip this section.
2. Request a separate `reviewer` with the routing command that it prints. Give it the scope security review, the start commit and the whole output. It reads the paths of the plans without a security review first.
3. Show the user each problem. Run `bug-report` for it, stop the close and create a fix plan with `plan-create`.
4. With no problem, run `python -m tools.milestone_close security-reviewed`. The milestone gate needs this pass for the current boundary diff.

## Next draft
1. Take the first draft that the status prints. Ask the user whether to open it now, or which other draft to open.
2. Check the draft against the closed milestone. Look for a feature that the closed milestone already delivered, dropped or changed. Look for an acceptance that no longer fits and for an out of scope item that is done now. Show the user each difference and the change that you propose.
3. Change the draft with the section Change of a draft of `milestone-create`. Its document review covers the changed lines. Without a change, run no review.
4. Run `python -m tools.milestone_create open <id>`.

## Premature close
1. Use this procedure only when the user asks to close the milestone early.
2. Close the active plan first with `plan-close`.
3. Ask the user for the goal of the new milestone and for the features to add.
4. Ask the user whether the open features and bugs go into the first draft or into a new milestone before the drafts.
   Run `milestone-create` for that milestone as a premature close. It writes or changes the draft, runs the document review and commits the draft.
5. Follow the section Security review. The gate of the premature close needs its pass too.
6. Run `python -m tools.milestone_close migrate <id of the new milestone>`. The same dependency audit applies.
7. On a merge conflict, follow steps 8 and 9 of the procedure with the migrate command.
