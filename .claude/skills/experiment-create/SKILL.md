---
name: experiment-create
description: Start a practical trial that can span sessions without a milestone. Use when the user wants to keep reproducible work or compare prototypes.
---
# experiment-create

Run `python -m tools.experiment` in the repository root. No milestone or project binding is necessary.

1. Check `python -m tools.experiment list` for related work. Use `experiment-run` for an existing trial. Keep one writer per trial and finish a command before another change.
2. Run `python -m tools.experiment create SLUG "TITLE" "QUESTION"`. Keep its folder and ID. Example: `create sample "Compare samples" "Which option uses less memory?"`.
3. Edit the title, summary and sections in `PROJECT.md`. Record the approach, prerequisites, exact inputs, versions, build, run commands, criteria, measurements, limits and the next action.
4. Link existing prototypes, tools and inputs in place with relative Markdown links such as `[Generator](tools/generate.py)` and `[Prototype](../../demo/main.py)`. Describe each retained tool and link each result file.
5. Never rely on a local build or temporary file for reproduction. Git ignores `tmp/` and `build/`.
6. Run `python -m tools.experiment index` and `python -m tools.experiment check`. Commit the document, index, sources, inputs, selected results and local tools together.
7. Continue with `experiment-run` when the user wants a run.
