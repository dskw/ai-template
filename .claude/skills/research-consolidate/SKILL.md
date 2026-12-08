---
name: research-consolidate
description: Checks each research file for removal and removes the files that the user approves. Use it at the end of a milestone and on user request.
---
# research-consolidate

The frame of a research file is in `docs/DOCS_CONVENTIONS.md`, section Research file.

## Procedure
1. Work in the main repository. Run `python -m tools.progress status`. Stop when a plan is active.
2. List the files of `docs/research/`. Split them into batches of max 15 files.
3. Start one `reviewer` agent per batch on the tier `standard`, with the scope document review. It judges each file against the section Reasons and writes no file.
4. The agent reports one line per file: keep or remove, the reason and its proof.
5. Search each file to remove for a reference to its id. Search `docs/design/`, `docs/wiki/`, the open milestone, each draft and each active plan. A file with a reference stays.
6. Show the user the files to remove, each with its path, its reason and its proof. Ask for the approval of the list.
7. Remove the approved files with `git rm`. Commit them with a message that names the count.

## Reasons
| Reason | Proof |
|---|---|
| The result holds for an implementation that the code no longer has | The code, the library or the approach that the file names is gone |
| A later research or a later feature replaced the result | The later file or the feature id |
| The file diagnoses one bug, and the bug is fixed | The bug id in a closed milestone |

## Rules
- A file stays when its reason has no proof.
- A file stays when it holds a decision of the user that no design document holds.
- An archived plan can name a removed file. Its text stays as it is.
