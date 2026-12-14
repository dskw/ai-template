# Experiments

Use `python -m tools.experiment` in the repository root. No milestone or project binding is necessary.

```mermaid
flowchart TD
    create[Create] --> active[Active]
    active -->|pause| paused[Paused]
    paused -->|resume| active
    active --> preview[Preview cleanup]
    preview --> verify{Checks pass after cleanup?}
    verify -->|no| active
    verify -->|yes| closed[Closed]
```

## Save a trial

```text
python -m tools.experiment create sample "Compare samples" "Which option uses less memory?"
python -m tools.experiment list
python -m tools.experiment run EXP001 tools/compare.py
python -m tools.experiment pause EXP001
python -m tools.experiment resume EXP001
```

Keep one writer per trial. Finish the current command before another change.
Edit the title, summary and sections in `PROJECT.md`. Record exact inputs, versions, commands, criteria, measurements, limits and the next action.
Use relative Markdown links such as `[Generator](tools/generate.py)` and `[Prototype](../../demo/main.py)`.
Describe each retained tool. Link each result file. Keep shared inputs and prototypes in place.
Never rely on a local build or temporary file for reproduction.

Run `python -m tools.experiment index` after edits. Run `python -m tools.experiment check`.
Commit the document, index, sources, inputs, selected results and local tools together. Git ignores `tmp/` and `build/`.

## Isolation

Inspect the program and its children before execution. Use trusted code only.
The runner accepts paths under the trial's `src/`, `tools/` and `tmp/`. Arguments follow the program.
It sets the working directory, home, cache and temporary variables to the trial's `tmp/`.
Read `EXPERIMENT_ROOT` for the experiment folder and `EXPERIMENT_TMP` for temporary output.
Set each additional toolchain output path explicitly. Keep downloads, caches, captures, logs, intermediate builds and disposable variants under that same directory.

The built-in runner supports trusted Python scripts with standard file operations.
Start a Python child with `subprocess.run([sys.executable, script, ...], check=True)` and wait for it.
The runner guards ordinary Python file operations and starts children with the same checks. It refuses shell commands and unsupported children.
Audit hooks cannot contain hostile code, native writes, inherited handles or descriptor-relative access.
Use an OS sandbox for those operations and for other languages. Stop if isolation remains uncertain.

Supply a verified external launcher before the program with `--sandbox ABSOLUTE_PATH`.
The launcher must enforce OS restrictions on the entire process tree. Verify this separately for the selected platform and toolchain.
Its `--experiment-probe` command must print `experiment-sandbox-v1` and exit successfully without writes. This checks only the interface.
The runner passes `WRITABLE_TMP READABLE_INPUTS PROGRAM [ARGS]` without a shell.
Permit writes only below the first path. Allow reads from these two paths and the required system runtime.
The input path is the repository for a trial and the retained build folder for verification.
Wait for every child. Return failure on a denied operation or a failed program.

## Close

1. Reproduce the result with empty temporary storage. Complete all sections. Replace the summary question with what you learned. Record the decision on adoption separately from the outcome.
2. Keep only the evidence needed to explain the result. Move selected evidence to `results/`. Use `--remove PATH` once per disposable file or folder.
3. For a useful executable, assemble only its entry point and runtime companions in `tmp/release/` or `tmp/debug/`. Prefer release for demonstrations and performance. Explain debug with `--debug-reason "REASON"`. Omit `--build` for data alone.
4. Preview the paths. Check every retained file for duplicate variants, intermediates, caches and raw logs. Resolve unclear files with the user. Never delete a shared input. The tool refuses links and junctions in the trial.
5. Repeat the command with the printed digest. The tool moves the selected package, removes temporary work, then starts the entry point with fresh temporary storage. It checks the retained files and links before closing.
6. After an interruption, inspect the files and preview again. Omit removal paths that no longer exist. Repair or replace a failed package in `build/`. Run `index` after an interrupted index write.

```text
python -m tools.experiment close EXP001 --outcome "Inconclusive" --remove tools/scratch.py
python -m tools.experiment close EXP002 --outcome "Lower peak memory" --build release/demo.py
```

Only track a final binary when the user explicitly selects it.
For adoption, use a project plan. Move reusable code into the product or project tools with independent tests.
The check rejects direct experiment paths in production sources and bindings. Review indirect dependencies too.
