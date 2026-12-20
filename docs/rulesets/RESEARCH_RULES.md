# Research rules

## Research file
A research file answers one question before the work on a feature. The skill `research-run` writes it through the `researcher` agent.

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
| D2008 | The researcher starts max 4 sub agents per research, each on the cheapest model class, and only for searches that read. |

## Experiments
| ID | Rule |
|---|---|
| D2010 | Research answers a question in writing. An experiment tests a question through practical work. Several experiments can reference one runnable prototype. |
| D2011 | `python -m tools.experiment` assigns a permanent folder and updates the index. Only the tool changes status, dates, outcome and build fields in `PROJECT.md`. |
| D2012 | An experiment starts active. Pause or resume it as needed. Only verified cleanup closes it. Keep the outcome separate from the status. |
| D2013 | Keep source in `src/`, inputs in `assets/`, local utilities in `tools/` and selected evidence in `results/`. Document each utility and link the evidence. |
| D2014 | Follow `tools/EXPERIMENTS.md` before execution or cleanup. Stop when a program cannot confine temporary work. Keep at most one runnable build. Track it only by explicit choice. |
| D2015 | Production code and setup tools never depend on an experiment. Adopt code or promote a utility through a project plan with independent tests. Document permanent evaluation tools in the developer wiki. |

## Document review
A document review checks a milestone file, a plan file, a research file or a dependency row.

| ID | Rule |
|---|---|
| D2100 | Count the new `Important` problems of each round. A round converges when it posts fewer than half of the round before. When a round does not converge, stop the review by reading. Run a spike on the open question, or cut the scope of the document. |
| D2101 | A document with unchecked fixes of `Important` problems is not committed. One short check of these fixes runs after the last round. It confirms or re-raises them and posts nothing new. |
