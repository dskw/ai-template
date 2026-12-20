---
name: step-manual
description: Builds the package of a manual check of a step, asks the user and records the answer at the step close. Use it from step-run when the verification of a step is a manual check.
---
# step-manual

The rules are in `docs/rulesets/MILESTONE_RULES.md`, section Milestone file, and `docs/rulesets/PLAN_RULES.md`, section Step execution.

## Evaluation
Before each round and whenever the scope changes, check whether any condition applies.
- The evaluation changes mechanics for comparison.
- A temporary build adds behavior that the product lacks.
- The user or agent compares variants before choosing one.
- The evaluation must continue across sessions.

If none applies, verify the existing behavior with the manual check.
Otherwise, pause the manual check before building another variant. Run `python -m tools.experiment list`.
Use `experiment-run` for a related active or paused trial. If none exists, use `experiment-create`.
Record the inputs, procedure, results and adoption decision in that experiment's `PROJECT.md`. Follow the skill `experiment-close` and the isolation rules D2016 to D2020.
Return to the manual check to verify the product. A trial cannot supply a manual pass.

## Package
1. Build the package yourself, without an agent, with `python -m tools.check_package <plan> --readme "<text>"`. Add `--mode <name>` for each part of the check in a named program mode. The readme text names what to start, what to check and what the user tells the agent. A milestone check package takes `milestone` in place of the plan.
2. The tool writes the package into the package folder of D310 of `docs/rulesets/MILESTONE_RULES.md`, with `readme.txt` and one start script per part and per mode. It starts each script once and stops the programs that it started.
3. When the tool names a failed script, start the `implementor` agent with the output of the tool. It fixes the cause and commits. Repeat from Evaluation. Quote the package path that the tool prints when you ask the user.

## Step close
1. Run `python -m tools.step_close close <step>` first. It accepts an earlier pass of the same check while no product file changed since. A product file includes each file of `manual_check_folders`, as D308 of `docs/rulesets/MILESTONE_RULES.md` names it. When it asks, ask the user to run the check, and pass the answer with `python -m tools.step_close close <step> --answer <yes|no>`. With `confirm_step_close = "agent"` in the project bindings, pass a yes of the user with `--confirmed` instead. Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds.
2. When the user delegated the check to the agent, run the check yourself and add `--by agent`.
3. For tuning requests, check Evaluation before assigning changes. For ordinary tuning, pass `--answer no`. Start the implementor with the requests in the same step. It applies them and commits. Repeat from Evaluation.
4. When the user asks for a new way, run the skill `step-retry`.
