---
name: wiki-write
description: Writes the developer wiki from the source. It updates the pages that a plan affects, or runs a full rewrite after an approved page plan. Use it from plan-close and project-init, and when the user asks for a rewrite.
---
# wiki-write

The rules are in `docs/rulesets/WIKI_RULES.md`. The model page is `tools/wiki/example-system-page.md`.
With `wiki = "off"`, skip Update. Only Full rewrite switches the wiki on. The access rules are D2449 to D2455.

## Page plan
1. Read the section Wiki of `docs/rulesets/PROJECT_RULES.md`, `docs/WIKI_PLAN.md`, an existing reader brief of the design and the source tree.
2. Propose the settings of the section Wiki: reader, extra groups, long pages, screenshot surfaces, capture command and page budget.
3. Propose the page plan under D2402, D2403 and D2417. Give each page its type and the questions that a new developer asks. Stay within the page budget.
4. Ask the user to approve the settings and the page plan. Write both files only after the approval. In a plan, both are approval paths.

## Update
1. At a plan close, run `python -m tools.wiki_write open update`, then `python -m tools.step_close diff plan`. Trace each changed behavior through its callers and consumers. Search for removed names too. A search reaches the pages only with `docs/wiki` as its path.
2. Name the sections of the planned pages that the change affects, and each stale citation that the window printed. For a new page, follow Page plan first.
3. Start a fresh `implementor` on the tier `deep` with the worktree, the pages and their sections. Use `light` only for a link or name repair.
4. The agent reads the code of each affected section and rewrites the section from it under D2400 to D2448. It appends no change note.
5. The agent adds each new term to the glossary and each new page to the page map of `README.md`. It rechecks the figures and captions of the changed sections.
6. Run `python -m tools.build_wiki_bundle`, then `python -m tools.build_wiki_bundle check`. Fix each error. Read each warning and decide it under D2414. Run each wiki command of `[commands]`.
7. Commit the pages, or report why no page needs a change. At initialization, leave the commit to `project-init`.

## Full rewrite
1. Follow Page plan. Continue only with an approved page plan.
2. First step: ask the user and run `python -m tools.wiki_write open rewrite --answer <yes|no>` alone. Set `wiki = "on"` in `tools/project.toml`. Remove each old page from `docs/wiki/`, from `_sidebar.md` and its captures from `figures.json`. Write `README.md` and `start/glossary.md`, and commit.
3. Each later step adds pages of the page plan: add each to the sidebar, and write it from the source with one `implementor` on the tier `deep`.
4. The writer can read a page of the newest `wiki/` tag or of the Git history as a hint. It verifies each statement in the source.
5. Keep-or-delete pass: for each old page, decide with the page plan whether its content moves into a planned page or goes. Report each deleted topic to the user.
6. Capture the screenshots of D2411 with the capture command. Without a capture command, report the missing surfaces.
7. Run step 6 of Update after each step. Each commit passes the check.
8. Start a fresh `reviewer` on the tier `standard` per page for the reader check of RV011 in `docs/rulesets/REVIEW_RULES.md`.
9. Commit the fixes and run `python -m tools.wiki_write close`.

## Repair
1. Use it when the check names a stale citation of D2455 without an active plan. Ask the user and run `python -m tools.wiki_write open repair --answer <yes|no>` alone.
2. Start a fresh `implementor` on the tier `light` with the printed citations. It removes or replaces each one from the source and changes no other line.
3. Run step 6 of Update. Commit the pages and run `python -m tools.wiki_write close`.
