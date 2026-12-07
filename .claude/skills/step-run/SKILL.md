---
name: step-run
description: Implements the next step of the plan of this worktree with code, evidence, review, answers and the step gate. Use it in the worktree of a plan for the step that the status prints, also for a fix step.
---
# step-run

The rules are in `docs/DOCS_CONVENTIONS.md`, section Step execution, and in the code and test conventions. The main session orchestrates: it runs the tools of the step state, starts the agents and reads their reports, not the code.
Change the directory to the worktree of the plan right before each agent start, unless an agent of another plan runs. Name the worktree in the task of the agent.
Before each command with `--answer`, ask the user in the chat and wait for the answer. A request for a change is not its approval. Run that command alone, with no second command.
An agent task holds the goal and only what the agent cannot read itself, with no implementation step and no test instruction. It names no memory, step row or dependency row. The rules are in `docs/DOCS_CONVENTIONS.md`, section Agent tasks.

## Procedure
1. Run `python -m tools.progress status` in the worktree of the plan. Take the step that it prints.
2. Run `python -m tools.step_close start <step>` before the first write to a source or test file. The pre-commit check rejects code of a step that has not started.
3. Read the step row in `plan.md`. The implementor reads the design sections and the dependency rows of the step itself.
4. Start the `implementor` agent with the worktree, the plan folder, the step id and the task. Start it on the tier that the step start printed: the tier `light`, the tier `standard` or the tier `deep`. It implements the step, runs the verification and the tests whose files it changes, and commits.
5. Read its report. Answer each open question with the user when the report names one.
6. When the step changes a shared system, run the full suite once with `python -m tools.test --step <step>`. A shared system is code that the tests of more than one feature run through, as D1017 of `docs/DOCS_CONVENTIONS.md` names it. Name each failing test and the printed count of the tests that ran in the task of the review.
7. Run `review-step` with the notes of the report.
8. Start the `implementor` agent with the problem ids for the fixes, on the tier `standard` when each problem of the round is a `Nit`. It commits each fix and answers each problem with `python -m tools.step_close answer-problem`, a fix with `--fixed-by HEAD`. A new answer to a re-raised problem takes `--replace`.
9. When the round posted an `Important` problem or re-raised a problem, run `review-step` for the next round, up to round 3. The review command opens that round also without a new `Important` problem.
10. When a protected path changed, ask the user, and run `python -m tools.approve <plan> <step> --answer <yes|no>`.
11. Run `python -m tools.step_close close <step>`. Fix each item that the gate names and run it again.

## Several plans in one session
1. Start max one agent that writes per worktree at a time. Its first write binds it to that worktree, and the write hook refuses its writes into another worktree.
2. Never change the directory of the session while an agent runs. Start the agent of another plan from the current directory, and name its worktree in the task.
3. Run each state tool of a plan in a sub shell with the worktree as its directory, for example `(cd <worktree> && python -m tools.step_close close <step>)`.
4. The hooks judge a write of an agent against the root of its path. When the hook input names no agent, the directory of the session stays the root. Parallel plans then need one session per worktree.

## Research step
A step with the verification `COMMAND research_check passes` is a research step. Run `python -m tools.step_close start <step>`, then the skill `research-run` with its section Research step of a plan. No implementor agent runs, and the step changes no source file and no test file. Then continue at step 10 of the procedure.

## Fix plan step
The implementor writes the regression test first when the acceptance of the bug is a test. It runs the test with the options `--step` and `--fails` on the code without the fix, and with `--step` after the fix. The evidence shows the failing run before the passing run, and the step gate refuses the close without it.
A bug can sit in the test, so the old test passes on correct code. Then the implementor uses a mutation run as the failing run. The mutation breaks the behavior that the test guards. The implementor writes the mutation as a patch into the folder `tmp/` of the plan and runs `python -m tools.test <name> --step <step> --mutation <patch>`. The tool applies the patch, runs the test and takes the patch back. The implementor names the patch in its report. Each further bug of a shared cause gets its failing run the same way.

## Failed test
Never run a failed test again by hand to make a gate pass. The test tool runs it three more times alone. `fails in n of 4 runs` names a cause in the timeline or the order of the test: fix that cause.

## Agent that waits
An agent waits for its own build or test run in the foreground with the `wait` mode of the tool. Its report gate refuses while a run is active. When an agent still stops with an active run, send it a message to call the `wait` mode of that tool until it prints the result. Read a saved report again in the folder `tmp/reports/` of the plan folder.

## Test that the plan did not name
When a report or a review names tests that the verification of the plan does not hold, run `python -m tools.step_close add-check "TEST <name> passes" ["TEST <name> passes" ...] --source <source>` once with the whole list. Ask the user nothing. The source is `report` for a report, else the id of the review problem. The tool records each added line with its source. It adds no line when one line breaks the form, and names that line.

## Test that a step deleted
When a step deletes a test on a decision of the user, and the verification of the plan holds its check line, ask the user. After the approval, run `python -m tools.step_close remove-check "TEST <name> passes" ["TEST <name> passes" ...] --answer yes` once with each line. The tool refuses a check that a step or a named dependency row needs, and then removes no line.

## Work outside the step
The implementor implements no need that the step text does not cover. It adds a row with the next id to `extensions.md` of the plan, with `Decision` and `Detail` empty.
A worktree holds no write to a shared file of the milestone. A fact for the memory becomes a row of `extensions.md` with the prefix `Memory:`, a setup finding one with the prefix `Setup:`. The plan close saves them in the main repository.
A report or a review can name a row of `docs/DEPENDENCIES.md` whose trigger the step meets and that its `Dependencies` cell does not name. Run `python -m tools.step_close set-dependencies <step> "<ids>"` with each id that the step meets. It adds the validation of each row that is a check to the verification of the plan.

## Important problem open after round 3
1. Show the user each open problem, also a non-breaking one, with its trigger and its fix. Ask for a new approach or an acceptance with a reason.
2. For an acceptance, run `python -m tools.step_close unblock <step> --answer "<reason of the user>"` and close the step. The plan close reports each accepted problem as a bug.
3. For a new approach, run `python -m tools.step_close revert <step>`. The revert keeps the commits outside the step.
4. Check a new step text with `python -m tools.docs_lint text "<text>" --kind step` before you show it to the user. When the user approved it, run `python -m tools.step_close set-text <step> "<text>" --answer yes`. It takes each step that is not complete.
5. When the new approach needs a refactor first, add the refactor feature in the main repository with `python -m tools.progress add-feature`, then run `python -m tools.plan_close sync` in the worktree. After the approval of the user, run `python -m tools.step_close insert-refactor <feature> "<text>" "<verification>" --answer yes`. The refactor step stands before the open steps and runs first.
6. Continue at step 4 of the procedure with the task of a new attempt and the open problems.
7. When the second attempt fails, run `python -m tools.step_close block <step>`. Show the user the open problems and ask how to continue.
8. Run `python -m tools.step_close unblock <step> --answer "<answer of the user>"`. Continue as the user decided.

## Manual verification
1. Build the package yourself, without an agent, with `python -m tools.check_package <plan> --readme "<text>"`. Add `--mode <name>` for each part of the check in a named program mode. The readme text names what to start, what to check and what the user tells the agent. A milestone check package takes `milestone` in place of the plan.
2. The tool writes the package into the package folder of D310 of `docs/DOCS_CONVENTIONS.md`, with `readme.txt` and one start script per part and per mode. It starts each script once and stops the programs that it started.
3. When the tool names a failed script, start the `implementor` agent with the output of the tool. It fixes the cause and commits. Then build the package again. Quote the package path that the tool prints when you ask the user.
4. Run `python -m tools.step_close close <step>` first. It accepts an earlier pass of the same check while no product file changed since. A product file includes each file of `manual_check_folders`, as D308 of `docs/DOCS_CONVENTIONS.md` names it. When it asks, ask the user to run the check, and pass the answer with `python -m tools.step_close close <step> --answer <yes|no>`. With `confirm_step_close = "agent"` in the project bindings, pass a yes of the user with `--confirmed` instead. Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds.
5. When the user delegated the check to the agent, run the check yourself and add `--by agent`.
6. When the user answers with tuning requests, pass `--answer no`. Start the implementor with the requests in the same step. It applies them and commits. Then build the package again. Ask again. Repeat until the user answers yes.
7. When the user asks for a new way, follow the section Important problem open after round 3.
