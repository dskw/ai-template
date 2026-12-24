---
name: step-run
description: Implements the next step of the plan of this worktree with code, evidence, review, answers and the step gate. Use it in the worktree of a plan for the step that the status prints, also for a fix step.
---
# step-run

The rules are in `docs/rulesets/PLAN_RULES.md`, section Step execution, and in the code rules and the test rules. The main session orchestrates: it runs the tools of the step state, starts the agents and reads their reports, not the code.
Change the directory to the worktree of the plan right before each agent start, unless an agent of another plan runs. Name the worktree in the task of the agent.

## Procedure
1. Run `python -m tools.progress status` in the worktree of the plan. Take the step that it prints. Follow any `resume:` guidance first. Reconcile local changes, commits, verification, evidence, approval and open review rows. Resume the first unfinished operation. Never replay a completed write or reuse a chat answer.
2. Run `python -m tools.step_close start <step>` before the first write to a source or test file. The pre-commit check rejects code of a step that has not started.
3. Read the step row in `plan.md`. For a research step, follow Research step below. Otherwise run `python -m tools.context prepare --role implementor --step <step>`. Use the index to select independent questions for `worker-batch`. The implementor reads the design sections and dependency rows itself.
4. Follow the routing rules D2527 to D2536 in `docs/rulesets/SETUP_RULES.md` for the `implementor` with the printed tier as the minimum. Omit `--task` on the tier `light`. Use `--task implementation` on the tier `standard` or the tier `deep`. Use `--task architecture` for structural decisions. Start a fresh agent with the worktree, plan folder, step id and goal under D2500. Pass a validated batch reference as optional evidence. Never forward the index. Before the start, follow Design write below when the step names a file under `docs/design/`. The agent implements the step, commits, and runs its verification and the tests whose files it changes on the committed tree.
5. Read its report. Answer each open question with the user when the report names one.
6. Run `review-step` with the notes of the report.
7. Start the `implementor` agent with the problem ids for the fixes, on the tier `standard` when each problem of the round is a `Nit`. It commits each fix and answers each problem with `python -m tools.step_close answer-problem`, a fix with `--fixed-by HEAD`. A new answer to a re-raised problem takes `--replace`.
8. When the round posted an `Important` problem or re-raised a problem, run `review-step` for the next round, up to the last round, `max_review_rounds` in the bindings. The review command opens that round also without a new `Important` problem.
9. When an approval path changed, ask the user, and run `python -m tools.approve <plan> <step> --answer <yes|no>`.
10. Run `python -m tools.step_close close <step>`. Fix each item that the gate names and run it again. The gate accepts the evidence of a passed run under T303 and starts each other check.

## Several plans in one session
1. Start max one agent that writes per worktree at a time. Its first write binds it to that worktree, and the write hook refuses its writes into another worktree.
2. Never change the directory of the session while an agent runs. Start the agent of another plan from the current directory, and name its worktree in the task.
3. Run each state tool of a plan in a sub shell with the worktree as its directory, for example `(cd <worktree> && python -m tools.step_close close <step>)`.
4. The hooks judge a write of an agent against the root of its path. When the hook input names no agent, the directory of the session stays the root. Parallel plans then need one session per worktree.

## Research step
A step with the verification `COMMAND research_check passes` is a research step. After the step starts, follow Research step of a plan in `research-run`. No implementor agent runs, and the step changes no source file and no test file. Then continue at step 9 of the procedure.
When the research needs a new step, a different check or an early end, run the skill `plan-replan`. Never block the plan for it.

## Design write
A step, a fix or a research result can name a file under `docs/design/`. Check `design_write` and `design_folders` in `tools/project.toml` under D2966 of `.agents/skills/project-init/BINDINGS.md`. When they do not allow the write, show the user the proposed design text and ask in the chat. After the user approves, run `python -m tools.approve "<design path>" edit --answer "<reason of the user>"` alone with the file or the folder of the design, after the step start and before the agent start. The approval holds until the first commit that changes that path or until the step close. Run it again before a later fix of the same file. Without the approval, leave the design file out of the task and report it to the user.

## Fix plan step
The implementor writes the regression test first and runs it with `--fails` before the fix, as `.agents/cases/fix-plan-step.md` names it. The step gate refuses the close without that failing run.

## Failed test
Never run a failed test again by hand to make a gate pass. The test tool runs it three more times alone. `fails in n of 4 runs` names a cause in the timeline or the order of the test: fix that cause.

## Agent that waits
An agent waits for its own build or test run in the foreground with the `wait` mode of the tool. Its stop hook refuses while a run is active. When an agent still stops with an active run, send it a message to call the `wait` mode of that tool until it prints the result. Read a saved report again in the folder `tmp/reports/` of the plan folder.

## Work outside the step
Record each new need outside the step in `extensions.md` with the next id and its source under D803. Leave `Decision` and `Detail` empty.
A worktree holds no write to a shared file of the milestone. A fact for the memory becomes a row of `extensions.md` with the prefix `Memory:`, a setup finding one with the prefix `Setup:`. The plan close saves them in the main repository.
A report or a review can name a dependency row of `docs/ARCHITECTURE.md` whose trigger the step meets and that its `Dependencies` cell does not name. Run `python -m tools.step_close set-dependencies <step> "<ids>"` with each id that the step meets. It adds the validation of each row that is a check to the verification of the plan.

## Rare cases
- An `Important` problem stays open after the last round: run the skill `step-retry`.
- The verification of the step is a manual check: run the skill `step-manual`.
