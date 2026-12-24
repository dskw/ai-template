---
name: project-update
description: Change the wiki settings or project bindings, or reassess the environment on request when no plan is active.
---
# project-update

The procedure and the formats are in `BINDINGS.md` of the skill `project-init`.

## Procedure
1. Run `python -m tools.progress status`. Stop when a plan is active.
2. Identify the requested changes or an environment reassessment. For the wiki settings or the page plan, follow Page plan in the `wiki-write` skill. Keep authored pages intact. For a switch of the wiki, follow the section Wiki switch. Include test reports, support folders, `defer_text_reviews` under D2943 and the design bindings under D2966 as binding options.
3. Follow the question rules of `project-init`. Show the current value first.
4. For environment changes, follow the proposal in `.agents/cases/project-environment.md` for the affected requirements.
5. Show only the proposed changes. Stop if none remain. Ask the user to confirm, change an answer or stop.
6. After confirmation, write only the approved brief or binding changes. A brief under `docs/design/` follows D1519. For environment changes, follow Apply in that procedure.
7. Run `python -m tools.project update <changed files>` with the approved paths, including the brief even when it alone changed. The tool also commits the generated files.
8. For provider changes, follow the rules D2545 to D2549 in `docs/rulesets/SETUP_RULES.md`.

## Wiki switch
1. To switch the wiki off, tell the user that a tag keeps the pages and that the starter state replaces them. Ask the user and run `python -m tools.wiki_write off --answer <yes|no>` alone. Report the tag.
2. To switch the wiki on, tell the user that Full rewrite of the `wiki-write` skill from the current project state is the only way.
3. Offer the pages of the newest `wiki/` tag as a hint for the page plan only. Restore no tagged page.
