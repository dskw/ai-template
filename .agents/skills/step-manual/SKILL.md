---
name: step-manual
description: Builds the package of a manual check of a step, asks the user and records the answer at the step close. Use it from step-run when the verification of a step is a manual check.
---
# step-manual

The rules are in `docs/DOCS_CONVENTIONS.md`, sections Milestone file and Step execution.

## Procedure
1. Build the package yourself, without an agent, with `python -m tools.check_package <plan> --readme "<text>"`. Add `--mode <name>` for each part of the check in a named program mode. The readme text names what to start, what to check and what the user tells the agent. A milestone check package takes `milestone` in place of the plan.
2. The tool writes the package into the package folder of D310 of `docs/DOCS_CONVENTIONS.md`, with `readme.txt` and one start script per part and per mode. It starts each script once and stops the programs that it started.
3. When the tool names a failed script, start the `implementor` agent with the output of the tool. It fixes the cause and commits. Then build the package again. Quote the package path that the tool prints when you ask the user.
4. Run `python -m tools.step_close close <step>` first. It accepts an earlier pass of the same check while no product file changed since. A product file includes each file of `manual_check_folders`, as D308 of `docs/DOCS_CONVENTIONS.md` names it. When it asks, ask the user to run the check, and pass the answer with `python -m tools.step_close close <step> --answer <yes|no>`. With `confirm_step_close = "agent"` in the project bindings, pass a yes of the user with `--confirmed` instead. Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds.
5. When the user delegated the check to the agent, run the check yourself and add `--by agent`.
6. When the user answers with tuning requests, pass `--answer no`. Start the implementor with the requests in the same step. It applies them and commits. Then build the package again. Ask again. Repeat until the user answers yes.
7. When the user asks for a new way, run the skill `step-retry`.
