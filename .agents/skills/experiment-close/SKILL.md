---
name: experiment-close
description: Close an experiment after a preview, cleanup and verification. Use for any outcome, including negative and inconclusive results.
---
# experiment-close

1. Read `tools/EXPERIMENTS.md` and the selected `PROJECT.md`. Finish every section. Update the summary with what the trial showed.
2. Check reproducibility from retained files. Stop all processes. Stage one useful build only when needed.
3. Run `python -m tools.experiment close ID --outcome "RESULT"` with the selection options in the guide. Show the paths to keep and remove. Resolve ambiguous files with the user.
4. Repeat the command with the preview's `--apply DIGEST`. After a failure, keep the same ID. Correct the cause and preview again.
5. Save the document and index together. Report the result and adoption decision. Use normal project work for adoption.
