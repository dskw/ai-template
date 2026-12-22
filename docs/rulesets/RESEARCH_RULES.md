# Research rules

## Research file
| ID | Rule |
|---|---|
| D2000 | The file has the name `[ID]-[NAME].md`, with an id that `python -m tools.research start` gives. The first line is the title with the id and the subject. One line under the title holds the date and the scope. |
| D2001 | The file marks each fact as `run` when an experiment or a spike showed it, or as `read` when only a source states it. It marks each statement that the research did not verify as not verified. |
| D2002 | A research on a change of existing code can run a spike. `python -m tools.research spike <id>` creates the branch `spike/<id>` and its worktree, and `spike-end <id>` deletes both. In a spike, the `implementor` agent builds the core of the change and runs the whole suite. The research file lists each failure with its cause. No commit of a spike reaches the milestone branch. |
| D2003 | A step that rests on a fact that the research marks as `read` says so in its text. |
| D2004 | The file ends with a recommendation or the lessons for the project, then the section `Sources`. Each part between that frame has the shape that fits the subject. No rule prescribes a further section. |
| D2005 | `python -m tools.research check` checks the frame of a research file. |
| D2006 | A recommendation that changes the design goes to the user. Only the user changes a design document. |
| D2007 | A feature needs research when a trigger of the section Research of the skill `plan-create` holds. |
| D2008 | The researcher starts subagents only for read-only searches on the cheapest model class within the available slots. |
| D2009 | A wiki page is no source of a research. Cite the code, the design, a run or an outside source. `python -m tools.research check` refuses a path under `docs/wiki`. |

## Experiments
| ID | Rule |
|---|---|
| D2010 | Research answers a question in writing. An experiment tests a question through practical work. Several experiments can reference one runnable prototype. |
| D2011 | `python -m tools.experiment` assigns a permanent folder and updates the index. Only the tool changes status, dates, outcome and build fields in `PROJECT.md`. |
| D2012 | An experiment starts active. Pause or resume it as needed. Only verified cleanup closes it. Keep the outcome separate from the status. |
| D2013 | Keep source in `src/`, inputs in `assets/`, local utilities in `tools/` and selected evidence in `results/`. Document each utility and link the evidence. |
| D2014 | Follow the isolation rules D2016 to D2020 before execution or cleanup. Stop when a program cannot confine temporary work. Keep at most one runnable build. Track it only by explicit choice. |
| D2015 | Production code and setup tools never depend on an experiment. By default, port reusable code, assets and generators into the product or project tools through a project plan. Adapt them as needed. Write new tests and fixtures independently of the experiment. Document permanent evaluation tools in `docs/ARCHITECTURE.md`. |
| D2016 | Inspect the program and its children before execution. Run trusted code only. The runner accepts paths under the trial's `src/`, `tools/` and `tmp/`. Arguments follow the program. |
| D2017 | The runner sets the working directory, home, cache and temporary variables to the trial's `tmp/`. A program reads `EXPERIMENT_ROOT` and `EXPERIMENT_TMP`. Set each additional toolchain output path explicitly. Keep downloads, caches, captures, logs, intermediate builds and disposable variants under `tmp/`. |
| D2018 | The built-in runner supports trusted Python scripts with standard file operations. A Python child starts with `subprocess.run([sys.executable, script, ...], check=True)` and waits for it. The runner refuses shell commands and unsupported children. |
| D2019 | Audit hooks cannot contain hostile code, native writes, inherited handles or descriptor-relative access. Use an OS sandbox for those operations and for other languages. Stop when isolation stays uncertain. |
| D2020 | An external launcher from `--sandbox ABSOLUTE_PATH` enforces OS restrictions on the whole process tree. Verify it for the platform and toolchain. It writes only below the first path. It reads only the two input paths and the system runtime. It waits for each child and fails on a denied operation. The runner passes `WRITABLE_TMP READABLE_INPUTS PROGRAM [ARGS]` without a shell. The input path is the repository for a trial and the retained build folder for verification. |
| D2021 | Review indirect dependencies of production sources on an experiment. The check rejects only direct experiment paths in production sources and bindings. |

## Document review
| ID | Rule |
|---|---|
| D2100 | In a document review of a milestone file, a plan file, a research file or a dependency row, count the new `Important` problems of each round. A round converges when it posts fewer than half of the round before. When a round does not converge, stop the review by reading. Run a spike on the open question, or cut the scope of the document. |
| D2101 | A document with unchecked fixes of `Important` problems is not committed. One short check of these fixes runs after the last round. It confirms or re-raises them and posts nothing new. |
