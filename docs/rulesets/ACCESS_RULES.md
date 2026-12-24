# Access rules

## Approval records and write protection
| ID | Rule |
|---|---|
| D1500 | The protected paths are in `docs/rulesets/REVIEW_RULES.md`: the setup paths and the approval paths. |
| D1501 | A step that changes an approval path needs `python -m tools.approve <plan> <step>` before the step gate. A plan close that changes an approval path after the merge needs `python -m tools.approve <plan> close` before the plan gate. |
| D1502 | Commit before the approval. The record holds the `HEAD` hash. A later change to an approval path invalidates it. |
| D1503 | Ask the user in the chat first, and wait for the answer. A request for a change is not its approval. Then pass the answer with `--answer`. Never answer for the user. A delegated manual check gets `--by agent`. |
| D1504 | A command that changes or loosens a decision of the user takes `--answer`. The permission rule on `--answer` is the user key. It stays as it is, in each permission mode. |
| D1505 | A state of a step blocks one command only: a complete step takes no new text. An `unblock` and a drop take the reason of the user as the value of `--answer`. |
| D1506 | The bash guard of `agent_guard` refuses a command that holds `--answer` and a second command, also in the main session. Only a leading `cd <folder> &&` may stand before it. |
| D1507 | Where the provider has a permission rule for it, the provider asks the user before each command that holds `--answer`. It asks too before a command that names the variable of a tool commit, and an agent never sets that variable. The same holds for a command that imports a module of the tools into a line of code. The user can approve such a command for a repair by hand. |
| D1508 | A milestone file and a plan file are editable while `status` is `draft`. After that, `python -m tools.approve <plan or milestone> edit` opens the file for the next commit. |
| D1519 | The agent writes `docs/design/` only before the commit of the bindings in `project-init` and `project-takeover`, with `design_write = "agent"`, in a folder of `design_folders`, or after `python -m tools.approve <file or folder under docs/design/> edit`. That approval opens the path until the first commit that changes it, or until the next close of a step, a plan or a milestone. It needs no clean work tree, and its path can hold a space. The pre-write hook refuses each other write, and the agent shows the user the proposed design text. |
| D1509 | After the creation commit, each write to a milestone file, `plan.md`, `progress.md` and `PROGRESS.md` goes through a tool. The commit check of `python -m tools.check` refuses each other commit of such a file. |
| D1510 | Never delete, rename or move a milestone file, a plan folder or an archive entry by hand. |
| D1511 | Never edit a generated file. Edit the source and run the generator. |
| D1512 | Write only inside the repository. A temporary file goes into `docs/plans/<plan>/tmp/`, `docs/research/tmp/` or `docs/milestones/tmp/`. This holds for each script and each test of the project too, and each run deletes its own files. `python -m tools.check` reports a script or a test that calls the temporary folder of the system without a base folder. It reads the test folders, the folder of `project_tools` and each shell script outside the source folders, never a product file. The binding `system_temp_files` exempts a file. For an experiment use only its own `tmp/`, including for child processes. |
| D1513 | Outside the repository, the pre-write hook allows only the user folder of the provider. The bash guard of `agent_guard` refuses a path outside the repository in a command of an agent. |
| D1514 | The bash guard of `agent_guard` allows the folders of `toolchain_folders` and `dependency_source`. It checks the other paths of an agent only. In a command of the main session it refuses the temporary folder of the system only where the command writes or works there. Such a place is a redirect target, the target of a change of folder, or an argument of a command that creates or copies files. A path in a quoted text, a search pattern or a command of another machine passes. A variable name matches in its exact case. |
| D1515 | An agent reads a dependency only in the folder that `python -m tools.project source` prints, never in a folder of the user account. It never asks for a permission to read outside the repository. |
| D1516 | The pre-write hook and `agent_guard` judge the work of an agent against the root of its path. |
| D1517 | A plan never changes a setup path. The step gate and the commit hook refuse such a change on a plan branch, also with an approval. A need for a setup change goes to `extensions.md` with the prefix `Setup:`. |
| D1518 | Never make a commit of the table `Commits` by hand. |

## Commits
| Commit message | Tool |
|---|---|
| `Project initialized`, `Project updated` | `project init`, `project update` |
| `Milestone drafted: M004`, `Milestone draft removed: M004` | `milestone_create commit`, `milestone_create remove` |
| `Milestone parked: M003`, `Milestone order set: M003 M001`, `Milestones renumbered: M003 M001` | `milestone_create park`, `milestone_create order`, `milestone_create renumber` |
| `Milestone created: M003` | `milestone_create open`, `milestone_close migrate` |
| `Plan created: M003-P002` | `plan_create commit` |
| `Step started: M003-P002 S01`, `Step reviewed:`, `Step blocked:`, `Step unblocked:`, `Fix step added:` | `step_close start`, `review`, `block`, `unblock`, `add-fix` |
| `Problem added: M003-P002 N01`, `Problem answered:`, `Problem checked:` | `step_close add-problem`, `answer-problem`, `check-problem` |
| `Evidence: M003-P002 S01`, `Evidence: M003-P002 N03` | `test --step`, `step_close add-evidence` |
| `Test run recorded: M003-P002` | `test` without `--step`, `plan_close reviewed`, `plan_close merge` |
| `Approval recorded: M003-P002 S01`, `Approval recorded: M003-P002 edit` | `approve` |
| `Step closed: M003-P002 S01` | `step_close close` |
| `Feature added: M003 F06`, `Feature dropped: M003 F06 <reason>`, `Feature changed: M003 F06` | `progress add-feature`, `progress drop-feature`, `progress set-feature` |
| `Dependency added: DEP-02`, `Dependency changed: DEP-02`, `Dependency removed: DEP-02 M003-P002` | `architecture add`, `architecture change`, `architecture remove` |
| `Layer added: core`, `Layer changed: core`, `Layer removed: core M003-P002` | `architecture layer`, `architecture remove` |
| `Bug reported: M003 B01` | `progress add-bug` |
| `Bug fixed: M003 B01` | `plan_close` |
| `Bug dropped: M003 B02 <reason>` | `progress drop-bug` |
| `Idea added: IDEA001` | `ideas add` |
| `Ideas consolidated` | `ideas consolidate` |
| `Ideas removed: IDEA001 IDEA002 <reason>` | `ideas remove` |
| `Milestone updated: M003` | `progress set-goal`, `progress out-of-scope` |
| `Plan synced: M003-P002`, `Plan synced with conflicts: M003-P002` | `plan_close sync` |
| `Plan blocked: M003-P002`, `Plan unblocked: M003-P002`, `Plan stopped: M003-P002` | `plan_close block`, `plan_close unblock`, `plan_close stop` |
| `Plan reviewed: M003-P002`, `Tuning done:`, `Manual check recorded: M003-P002`, `Bug verified: M003-P002 B01` | `plan_close reviewed`, `tuning`, `check`, `verify-bug` |
| `Review completed: M003-P002 S01 1 review` | `step_close complete-review` |
| `Review deferred: M003-P002 S01` | `step_close review` |
| `Review passed: M003-P002` | `plan_close review-passed` |
| `Plan merged: M003-P002` | `plan_close merge`, as the squash commit on the milestone branch |
| `Milestone reviewed: M003` | `milestone_close reviewed` |
| `Milestone security reviewed: M003` | `milestone_close security-reviewed` |
| `Manual check recorded: M003-P002 S01` | `step_close close`, for a failed manual check |
| `Manual check recorded: M003 F01` | `milestone_close check` |
| `Plan closed: M003-P002` | `plan_close` |
| `Wiki switched off: wiki/2026-11-10` | `wiki_write off` |
| `Version: 1.12.0` | `milestone_close`, on the milestone branch |
| `Milestone closed: M003 1.12.0` | `milestone_close`, on the milestone branch and as the squash commit on the main branch |

| ID | Rule |
|---|---|
| D1600 | No tool pushes, pulls or fetches. The user pushes. |
| D1601 | The main branch holds the closed milestones. Its name is `main_branch` in `tools/project.toml`. It gets one commit per milestone: `Milestone closed: M003 1.12.0`, the goal and the done, dropped and migrated features. |
| D1602 | Each milestone has one branch, for example `milestone/M003-route-planning`. Each commit of the milestone is on it. |
| D1603 | Each plan has one branch from the milestone branch, for example `plan/M003-P002`. The milestone branch gets the commits `Plan merged:` and `Plan closed:` per plan. |
| D1604 | The tag `closed/<plan id>` keeps the commits of a plan branch, the tag `milestone/<id>` those of a milestone branch. The tag `wiki/<date>` keeps the pages of a wiki before its switch to off. The user pushes the tags. |
| D1605 | A tool stops on the wrong branch, on a detached `HEAD`, or during an open merge or rebase. |
| D1606 | Resolve a merge conflict of the milestone close, run `git add`, then run the tool again. |
| D1607 | The commits of the milestone branch stay on that branch until the tool deletes it. A tool reads the history of the main branch for no state. |
| D1608 | Each active plan has one worktree, and the plan close removes it. Do not create a different worktree unless the user asks. |
| D1609 | A commit message holds no `Co-Authored-By` line. |

## User involvement
| ID | Rule |
|---|---|
| D3000 | Ask the user for an answer of `project-init` or `project-update` and the MCP server list. Ask for a manual check or an acceptance or decision that the design does not give. Ask for approval of a protected path, a blocked step, a blocked plan and project tuning changes. Ask for project extension decisions, dropped features or bugs, the bug list of a bugfix phase and each new dependency. Ask for a premature close with the new goal, a major version and a conflict with `DEPLOYMENT.md`. |
| D3001 | Everything else runs without the user. |
