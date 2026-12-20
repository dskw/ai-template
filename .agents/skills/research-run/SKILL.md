---
name: research-run
description: Answers one open question with a research file through the researcher agent, a document review and a commit. Use it when plan-create or a research step needs a fact that nobody verified, or when the user asks for research.
---
# research-run

The frame of a research file is in `docs/rulesets/RESEARCH_RULES.md`, section Research file. The main session orchestrates: it runs the tool, starts the agents and reads their reports.

## Procedure
1. Write the question as one sentence. Name the feature or the decision that needs the answer.
2. Search `docs/research/` for a file that answers the question. When one exists and its facts still hold, report it and stop. Check `python -m tools.experiment list` for relevant trials. Cite their project documents as sources.
3. Choose a short name in lower case with hyphens. Run `python -m tools.research start <name>` in the worktree of the plan, or in the main repository for research outside a plan. It prints the path of the file. The id names the plan, `M[NNN]-P[NNN]-R[NN]`, or only the milestone outside a plan, `M[NNN]-R[NN]`. Plans in parallel worktrees therefore never share an id. Use the whole id in each later command.
4. Start the `researcher` agent with the question, the path of the file and the worktree of step 3. Name the design sections and the code paths that the question touches.
5. Read its report, not its sources.
6. Start a fresh `reviewer` for document review. For a research step, route it with the printed `python -m tools.routing review <step>`. Otherwise use the tier `standard` and omit `--task`. Name the question, file path and worktree of step 3.
7. When the review posted a problem, start the `researcher` agent with the problems. After an `Important` problem, follow Research step of a plan below or repeat step 6 for research outside a plan. Follow the section Document review of `docs/rulesets/RESEARCH_RULES.md`: count the rounds, stop a round that does not converge, and run the short check after the last round.
8. For research outside a plan, run `python -m tools.research commit <id>` only when the short check confirmed each fix of an `Important` problem.
9. Tell the user the recommendation and the open points. When a fact contradicts a design document, ask the user how the design changes.

## Research step of a plan
1. The question is the text of the step. After `step-run` starts the step, run `python -m tools.context prepare --role researcher --step <step>` in the plan worktree. Check existing research, evidence and review records. Resume the procedure at the first unfinished operation with the existing research id when available. Never forward the index. For a fix plan diagnosis, name each bug evidence file in the task.
2. Before the first document review, commit the research file with `python -m tools.research commit <id>`. For each review, run `python -m tools.test "COMMAND research_check passes" --step <step>` for evidence, then `python -m tools.step_close review <step>`. For an open round, follow Resume a review in `review-step` instead. When the tool reports document-only fixes, skip the reviewer. Read the changed lines in the main session. Record each result with `python -m tools.step_close check-problem` as `confirmed` or `re-raised <trigger>`. Give the reviewer of step 6 the round and review revision. Run a separate security review when the tool requires it. Follow Record a verdict in `review-step` for each required scope, also for zero problems. Record earlier checks with `check-problem`.
3. After the researcher fixed the problems of a round, run `python -m tools.research finish <step>`. It commits the research file and answers each open problem of the step with that commit. After an `Important` problem, repeat step 2 or run the short check of `review-step` after the last round.
4. After the commit, compare the recommendation with each open step of the same feature.
5. When a step no longer fits, show the user the old and new step texts. Ask for approval in the chat and wait for the answer. After the approval, run `python -m tools.step_close set-text <step> "<text>" --answer yes` alone.
6. When the recommendation needs a new step or a different verification, run the skill `plan-replan`.

## Spike
Use a spike for a question about a change of existing code, when only running code can show the answer.
1. Run `python -m tools.research spike <id>`. It prints the spike worktree.
2. Start the `implementor` agent in the spike worktree with the core of the change as its task. It builds the core, runs the whole suite with `python -m tools.test` and reports each failure with its cause. It commits only on the spike branch.
3. Start the `researcher` agent with the report. It writes each failure and its cause into the research file and marks these facts as `run`.
4. Run `python -m tools.research spike-end <id>`. It deletes the spike worktree and its branch.

## Rules
- Research is input only. Never change a design document, a source file or a test file in this skill.
- One research file answers one question. A second question gets its own file.
