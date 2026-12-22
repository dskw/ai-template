---
name: experiment-close
description: Close an experiment after a preview, cleanup and verification. Use for any outcome, including negative and inconclusive results.
---
# experiment-close

1. Read the selected `PROJECT.md`. Reproduce the result from retained files with empty temporary storage. Stop all processes.
2. Complete all sections. Replace the summary question with what you learned. In `Adoption`, list each part with `port`, `adapt` or `discard` and a reason. Keep the sources for each port or adaptation.
3. Keep only the evidence that explains the result. Move selected evidence to `results/`. Pass `--remove PATH` once per disposable file or folder.
4. For a useful executable, assemble only its entry point and runtime companions in `tmp/release/` or `tmp/debug/` with `--build`. Prefer release for demonstrations and performance. Explain debug with `--debug-reason "REASON"`. Omit `--build` for data alone. Track a final binary only when the user selects it.
5. Run `python -m tools.experiment close ID --outcome "RESULT"` with those options. Examples: `close EXP001 --outcome "Inconclusive" --remove tools/scratch.py` and `close EXP002 --outcome "Lower peak memory" --build release/demo.py`.
6. Check the previewed paths for duplicate variants, intermediates, caches and raw logs. Resolve unclear files with the user. Never delete a shared input. The tool refuses links and junctions in the trial.
7. Repeat the command with the preview's `--apply DIGEST`. The tool moves the selected package, removes temporary work, starts the entry point with fresh temporary storage and checks the retained files and links.
8. After an interruption or failure, keep the same ID. Inspect the files, omit removal paths that no longer exist, repair or replace a failed package in `build/` and preview again. Run `index` after an interrupted index write.
9. Run `index` and `check`. Commit the document and index together. Report the result and the adoption decision. Follow D2015 for adoption. Port reusable parts by default. Write new independent tests and fixtures.
