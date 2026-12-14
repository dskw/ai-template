---
name: experiment-create
description: Start a practical trial that can span sessions without a milestone. Use when the user wants to keep reproducible work or compare prototypes.
---
# experiment-create

1. Read `tools/EXPERIMENTS.md`. Check `python -m tools.experiment list` for related work. Use `experiment-run` for an existing trial.
2. Run `python -m tools.experiment create SLUG "TITLE" "QUESTION"`. Keep its folder and ID.
3. Fill in the approach, prerequisites, build, run and criteria in `PROJECT.md`. Link existing prototypes, tools and inputs in place.
4. Save the document and index together under the guide. Continue with `experiment-run` when the user wants a run.
