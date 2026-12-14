---
name: project-update
description: Change project bindings or reassess the environment on request when no plan is active.
---
# project-update

The procedure and the formats are in `BINDINGS.md` of the skill `project-init`.

## Procedure
1. Run `python -m tools.progress status`. Stop when a plan is active.
2. Identify the requested changes or an environment reassessment. Include test reports, support folders and `defer_text_reviews` under D2943 as binding options.
3. Follow the question rules of `project-init`. Show the current value first.
4. Follow the proposal in `.agents/cases/project-environment.md` for the affected requirements.
5. Show only the proposed changes. Stop if none remain. Ask the user to confirm, change an answer or stop.
6. After confirmation, write the changed bindings. Follow Apply in that procedure.
7. For changed files, run `python -m tools.project update <changed binding files>` with the approved paths. The tool also commits the generated files.
8. For provider changes, follow Provider verification in `tools/PROVIDER.md`.
