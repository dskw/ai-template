---
name: plan-close
description: Closes a plan in two parts. In the worktree it runs the sync, the wiki update and the plan review. In the main repository it runs the merge, the bug reports, memory consolidation, tuning, extension decisions, bug verification and the plan gate. Use it when the status prints that no step is open.
---
# plan-close

The rules are in `docs/rulesets/PLAN_RULES.md`, sections Plan close, Tuning and Gates.

## Part 1: in the worktree of the plan
1. Run `python -m tools.progress status`. Continue only when it prints that no step is open. Follow `resume:` first. Reconcile any merge, review or archive in progress before starting another operation.
2. Run `python -m tools.plan_close sync`. For a conflict, resolve the files, run `git add` and run the command again.
3. Follow Update in the `wiki-write` skill. With `wiki = "off"`, skip this step.
4. When the plan verification names an on-demand check of `on_demand` in `tools/project.toml`, run `python -m tools.plan_close check`. It runs each such check without a current pass alone and records its result. The review pass and the merge refuse such a check without a current pass.
5. Run `review-plan` for any source or test change or any `review deferred` record in `problems.md`. A deferral requires a plan review even for documents alone. Run it too when `python -m tools.security scope <commit of Plan created:>` prints `security review: yes`. The merge refuses such a plan without a security verdict.
6. Run `python -m tools.wiki_write close`.
7. Tell the user that the plan is ready for the merge in the main repository.

## Part 2: in the main repository
1. Run `python -m tools.plan_close merge <plan>`. It runs the whole suite and each `COMMAND` check of the plan verification on the merged tree. It starts no run whose recorded pass holds under T315 of `docs/rulesets/TEST_RULES.md` and prints the pass that it accepts. It prints the count of the tests that ran next to the count of the tests that exist; tell the user both counts.
2. When the merge names a failure, go back to the worktree. A failing test goes into the task of `review-plan`, and a fix step carries the fix. Then run step 1 again.
3. Use `setup-finding` to classify each unanswered `Pre-existing` problem by cause under D906. For product bugs run `bug-report` with the plan and problem ids. Record the verified issue, project resolution or bug with `python -m tools.step_close answer-problem <problem> "<answer>"`. Replace a prior draft answer with `--replace`. Leave pending reports open.
4. Run `bug-report` for each problem whose answer of the user accepts it. These are the `accept` choice of a blocked plan and each accepted problem of a step.
5. Run `memory-consolidate`. Run `memory-save` for each row of `extensions.md` with the prefix `Memory:`. Classify each `Setup:` row through `setup-finding`. Publish only the shared part. Keep a pending row open.
6. Run `python -m tools.plan_close tuning`. For each `tune topic` line, first decide whether the topic is a rule on how to work or a coupling of two systems under AR010. Only a coupling can become a dependency row, through `architecture-add`. Then weigh a change of a present rule, before you add one. Decide whether a rule change helps and prepare it when it does. Also weigh a research on its cause, with a refactor feature as its possible result. Decide each other `tune` line the same way.
7. Show undecided project extensions and local tuning to the user. Report general tuning through `setup-finding`. State for each entry whether it names the cause of an open bug or of a problem that came back. Ask for the decisions.
8. Write each decision into `extensions.md` and preserve `Source` under D803. For a saved `Memory:` or resolved `Setup:` row use `dropped` with the destination or verified `finding #<number>` as reason. Run `python -m tools.progress add-feature` for each approved feature, after a check of its text with `python -m tools.docs_lint text "<text>" --type feature`. Use the type `refactor` for the decision `refactor`. For each deferred idea, run `idea-add` with the extension id under D802. When the new feature conflicts with an item of `Out of scope`, run `python -m tools.progress out-of-scope remove "<item>"` in the same turn.
9. Apply approved project tuning in `docs/rulesets/PROJECT_RULES.md`. Run `review-pattern` for each change of a review pattern.
10. Run `python -m tools.plan_close check`. It accepts an earlier pass of a manual check while no product file changed since, as D308 of `docs/rulesets/MILESTONE_RULES.md` names it. Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds, also for a test of a suite pass under T315. For a manual check, follow Evaluation and Package in `step-manual`. Ask the user with the package path that the tool prints, and pass the answer as the check tool prints. A `MANUAL` line of the plan verification is a manual check too, also when each feature has a test as acceptance. The plan gate refuses the close without its passed record.
11. For a fix plan, run `bug-fix`. For a refactor plan, run `architecture-remove` for each dependency whose trigger the refactor removed, and for each layer row whose modules it removed.
12. Run `python -m tools.licenses`. Add the row of each item that it lists to `docs/LICENSES.md`. Ask the user when the license answers of the bindings forbid the license.
13. Commit the writes of the steps before.
14. When an approval path changed, ask the user and run `python -m tools.approve <plan> close --answer <yes|no>`.
15. Ask the user to close the manual check package. Run `python -m tools.plan_close`. Fix each item that the gate names.
16. Report each new bug and each verified finding with its GitHub link. Name each pending report and its blocker.
17. After the close report, run `python -m tools.progress overview`. Show its output unchanged in one code block in the chat.

## Several plans in one session
Follow the section Several plans in one session of `step-run`. Run the tools of part 1 in a sub shell with the worktree of the plan as its directory. Run the tools of part 2 in a sub shell with the main repository as its directory. The wiki agent of part 1 is the one agent that writes in the worktree.

## Rules
- When the agent recommends no tuning change, it applies none and does not mention tuning to the user.
- One plan is in close at a time. Finish part 2 of a plan before the merge of the next plan.
- For a trial plan, stop after part 1, or earlier, on user request and run `python -m tools.plan_close park <plan> <label>` in the main repository. It keeps the result as `.worktrees/<plan>-<label>` and creates the worktree of the plan again at its first step start.
- Start the second run of a parked plan in a new session, after `python -m tools.provider profile <provider> <name>` set its profile. After both runs, start one `reviewer` agent per result with the scope plan review, on the model that the user names.
- `python -m tools.review_yield models` reports the runs per profile. The user chooses the result that part 2 merges.
- Add a feature of an approved extension with the type and the milestone that the user gives.
