---
name: project-update
description: Change the wiki reader brief or project bindings, or reassess the environment on request when no plan is active.
---
# project-update

The procedure and the formats are in `BINDINGS.md` of the skill `project-init`.

## Procedure
1. Run `python -m tools.progress status`. Stop when a plan is active.
2. Identify the requested changes or an environment reassessment. For a new or revised reader brief, follow Reader brief in `../plan-close/WIKI.md`. Keep authored pages intact. Include test reports, support folders and `defer_text_reviews` under D2943 as binding options.
3. Follow the question rules of `project-init`. Show the current value first.
4. For environment changes, follow the proposal in `.agents/cases/project-environment.md` for the affected requirements.
5. Show only the proposed changes. Stop if none remain. Ask the user to confirm, change an answer or stop.
6. After confirmation, write only the approved brief or binding changes. For environment changes, follow Apply in that procedure.
7. Run `python -m tools.project update <changed files>` with the approved paths, including the brief even when it alone changed. The tool also commits the generated files.
8. For provider changes, follow the rules D2545 to D2549 in `docs/rulesets/SETUP_RULES.md`.
