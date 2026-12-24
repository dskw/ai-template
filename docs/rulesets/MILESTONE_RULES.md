# Milestone rules

## Lifecycle
```mermaid
flowchart TD
    init[project-init] --> milestone[milestone-create]
    milestone --> plan[plan-create]
    plan --> step[step-run for the next step]
    step --> more{Open step?}
    more -->|yes| step
    more -->|no| close[plan-close]
    close --> open{Open feature or bug?}
    open -->|yes| plan
    open -->|no| finish[milestone-close]
    finish --> milestone
```

| ID | Rule |
|---|---|
| D200 | A milestone is a set of features that give the user one usable result. |
| D201 | A feature is one behavior that the user can see or measure. |
| D202 | A bug is one behavior that differs from the design or from a feature acceptance. |
| D203 | A plan implements features, or one part of a feature, or a list of bugs, or a refactor. |
| D204 | One milestone is open at a time. More than one plan can be active. A feature or a bug belongs to max one active plan. |
| D205 | Any number of milestones can have the status `draft`. A draft holds a later milestone. It has no plan and takes no bug report. It has no branch, unless the user parked its milestone. A park merges that branch into the main branch, and the reopening brings the branch up to the main branch. |
| D206 | A draft gets the next free milestone id. The drafts open in the stored order of the draft rows of `PROGRESS.md`. `python -m tools.milestone_create order` sets it and a parked milestone becomes first. `python -m tools.milestone_create renumber` gives the drafts their ids in that order. It rewrites each reference to a renamed draft in the tracked Markdown files that can name a draft. These are the drafts, the open milestone file, `docs/ARCHITECTURE.md`, `docs/IDEAS.md`, the memories and the files under `docs/design/`, `docs/research/` and `docs/plans/`. It keeps the id of each open or closed milestone, and it leaves the archives and the evidence of a plan as they are. Only the user changes this order. |
| D207 | Each active plan has the branch `plan/<plan id>` and the worktree `.worktrees/<plan id>/`. `python -m tools.plan_create commit` creates both. |
| D208 | The main repository holds the milestone branch. The milestone skills, the plan creation and the plan close run there, one at a time. |
| D209 | Each step, its reviews and the plan review run in the worktree of the plan. One agent writes in one worktree. One session can run the agents of several plans. |
| D210 | Only a session in the main repository writes the shared files. They are the milestone files, `PROGRESS.md`, the ideas file, the memory and the architecture file. |
| D211 | A need of a step for a shared file waits for the plan close. It goes to `extensions.md`: a new need as it is, a fact for the memory with the prefix `Memory:`, a setup finding with the prefix `Setup:`. |
| D212 | Each stage has a skill. The skill calls the tools. A tool makes each state change. Do not call a tool to skip the procedure of its skill. |
| D213 | Start only the step that `python -m tools.progress status` prints in the worktree of the plan. |

## Milestone file
```
---
id: M003
name: route-planning
status: open
created: 2026-11-08
closed:
---
# M003 Route planning

## Goal
The user can draw a route on the map, save it and load it again.

## Features
| ID | Feature | Type | Acceptance | Plans | State |
|---|---|---|---|---|---|
| F01 | Draw a route by clicking waypoints | new | TEST route_draw passes | M003-P001 | done |
| F02 | Save a route to a file | new | TEST route_save passes | M003-P002 | in progress |
| F03 | Check the route file by hand | update | MANUAL route_file_check | | open |

## Bugs
| ID | Bug | Feature | Source | Acceptance | Cause | Evidence |
|---|---|---|---|---|---|---|
| B01 | Save fails for routes with one waypoint | F02 | user | TEST bug_route_save_single passes | user The length check divides by the count of segments | evidence/M003-B01.md |
| B02 | Deleted waypoint still drawn until reload | M002-F04 | M003-P002 N07 | TEST bug_route_delete_redraw passes | | evidence/M003-B02.txt |

## Out of scope
- Route optimization

## Records
- feature dropped F04 old: open new: dropped The user wants no export 2026-11-12
```

| ID | Rule |
|---|---|
| D300 | `status` is `draft`, `open` or `closed`. |
| D301 | `python -m tools.milestone_create draft <name>` writes a draft, `commit <id>` validates and commits it, `open <id>` opens it when no milestone is open, and `remove <id>` deletes it. |
| D302 | `Goal` has one to three sentences. It names the user result, not the implementation. |
| D303 | A feature text has max 40 words. `Type` is `new`, `update` or `refactor`. A refactor changes the structure of the code and no behavior. It can add a structure for a later instance and change each caller of a moved structure. |
| D304 | A feature that another feature needs stands above it in the table. The text of the dependent feature names its id. |
| D305 | An acceptance is one check: `TEST <name> passes`, `COMMAND <name> passes` or `MANUAL <name>`. |
| D306 | The user runs a `MANUAL` check, or delegates it to the agent for one step or one plan. A tool records the answer and its source. |
| D307 | The record of a manual check names the check and the commit that the user checked. A later gate with the same check accepts a pass while no product file changed since that commit. |
| D308 | A product file is each file outside `docs/`, experiments and the setup, except a Markdown file. Each file in a folder of `manual_check_folders` of `tools/project.toml` is a product file too, also under `docs/`. After a change of one, the step gate, the plan gate and the milestone gate ask again and name the changed files. |
| D309 | Never pass an earlier answer of the user on to a later gate. The tool decides whether an earlier pass still holds. |
| D310 | A manual check package of a step or a plan goes into `docs/plans/<plan>/tmp/manual-check/`, one of the milestone close into `docs/milestones/tmp/manual-check/`. A close fails while a package is in use. A close stops only the processes whose program file lies in the folder of its own package. It never stops a program by its name. `python -m tools.check_package` builds each package, as D2929 names it. |
| D311 | `python -m tools.progress` writes `Plans` and `State`. `State` is `open`, `in progress`, `done`, `dropped` or `migrated`. Each state other than `open` stands in bold. |
| D312 | A feature is `done` when an archived plan lists it in `done` and no active plan references it. |
| D313 | After the document review, only the user adds, changes or deletes a feature. The user changes the `Goal` and the `Out of scope` list of the open milestone through `python -m tools.progress set-goal` and `out-of-scope`. |
| D314 | A need found during a plan goes to `extensions.md`. It becomes a feature only with user approval. |
| D315 | Only the user drops a feature. Ask with the reason. The dropped row keeps its acceptance. Its record `feature dropped` holds the old state and the reason. |
| D316 | The section `Records` of a milestone file is optional. It holds the records `feature dropped`, `feature changed`, `bug dropped`, `milestone reviewed`, `security skipped`, `security reviewed` and `edit approved`. Only a tool writes it. |
| D317 | `Out of scope` lists what the milestone does not deliver. Do not implement an item of this list. |
| D318 | A milestone with zero features and one or more bugs is valid. |
| D319 | The user changes the text of an open feature without an active plan with `python -m tools.progress set-feature`, which checks the text and records both texts. |

```mermaid
stateDiagram-v2
    state "in progress" as progress
    [*] --> open
    open --> progress: plan_create commit
    progress --> done: plan_close, acceptance passes
    progress --> progress: plan_close, acceptance fails
    open --> dropped: progress drop-feature
    progress --> dropped: progress drop-feature
    open --> migrated: milestone_close migrate
    progress --> migrated: milestone_close migrate
    done --> [*]
```

## Bugs
```mermaid
flowchart TD
    user[The user reports a bug] --> report[bug-report]
    review[A review finds a pre-existing product bug] --> report
    accept[The user accepts a problem of a blocked plan] --> report
    report --> test{Can a test show the bug?}
    test -->|yes| name[Acceptance: name of the regression test]
    test -->|no| manual[Acceptance: manual check]
    name --> add[python -m tools.progress add-bug]
    manual --> add
    add --> wait[The bug waits for a fix plan]
    wait --> fix[plan-create with type fix]
    fix --> run[step-run: test first, then the fix]
    run --> verify[bug-fix at plan close]
    verify --> removed[plan_close removes the row]
```

| ID | Rule |
|---|---|
| D400 | The `Bugs` table lists open bugs only. A tool removes a fixed or dropped bug. |
| D401 | A bug text has max 40 words. It names what the user sees, never a fix. |
| D402 | `Cause` is empty, `user <cause>` or `<research id> <cause>`, with max 20 words. The prefix names the source of the cause. |
| D403 | `Feature` is empty, a feature id of the milestone, or `M001-F03` for a feature of a different milestone. |
| D404 | `Source` is `user`, or the plan id and the problem id of the review. |
| D405 | A bug without acceptance is not added. Ask the user when you cannot derive it. |
| D406 | A bug of a closed milestone goes to the open milestone. When no milestone is open, create one with the goal `Fix the open bugs of version <version>`. |
| D407 | A bug reported during a plan does not change that plan. It waits for a fix plan. |
| D408 | The user chooses the bugs of a fix plan. In the bugfix phase the plan takes all open bugs. Tell the user the bug list before you write the plan of a bugfix phase. |
| D409 | Only the user drops a bug. The reason has max 40 words. It is the value of `--answer`. |
| D410 | A problem in a `done` feature is a bug. A feature plan never references a `done` feature. |
| D411 | `Evidence` links the record of a bug in `docs/milestones/evidence/`: the log of the failing run, or the steps to reproduce it. `python -m tools.progress add-bug` enforces it. |
| D412 | `python -m tools.progress add-bug` refuses an acceptance that runs the selftest of a setup tool. Decide by cause under D906. |

## Milestone close
| ID | Rule |
|---|---|
| D1300 | Before the acceptance checks and the final manual check, the milestone review checks the sum of the plans against the design. `python -m tools.milestone_close reviewed` records it. An `Important` problem of the milestone review becomes a bug or a refactor feature of the milestone. The review also runs on user request. |
| D1301 | `python -m tools.milestone_close check` runs each acceptance check of the feature table. |
| D1302 | `python -m tools.milestone_close` applies the gate, writes the version, archives the file, merges the branch with a squash, tags it as `milestone/<id>` and deletes it. |
| D1303 | The user can close a milestone early. Close the active plan first. |
| D1304 | For a premature close, the migrated features go into the first draft or into a new draft. The user chooses. The draft starts with the migrated features in id order and the migrated bugs, with new ids. |
| D1305 | `python -m tools.milestone_close migrate <new id>` closes the old milestone and opens the committed draft. |
| D1306 | A migrated feature keeps nothing from its old plans. The new milestone tracks it from the state `open`. |
| D1307 | After a close, `milestone-close` offers the first draft. Before the draft opens, check it against the closed milestone and run a document review of the changes. |
| D1308 | Both close commands save the milestone measurements before the temporary logs disappear. The archive commit includes the report and its data. |
| D1309 | Keep one HTML page per report in `docs/reviews/`. Give a recurring report a stable name. Name a one-off report `YYYYMMDD-HHMM-Title.html`. |
| D1310 | Put separate data files in a sibling folder with the page name minus `.html`. Omit that folder when the page needs no separate data. |
| D1311 | Each milestone close runs one security review over the boundary diff of the milestone. `python -m tools.milestone_close security` prints its start commit, the recorded paths of each plan with `security: skip` and the touched boundaries. The reviewer reads the recorded paths first. A problem becomes a bug of the bugfix phase. `python -m tools.milestone_close security-reviewed` records the pass. The pass holds until a boundary changes again, and the next review starts at it. A milestone whose diff touches no boundary needs no review. A premature close needs the same pass. |

## Versions and deployment
```
# v1.12.0 - 2026-10-28 18:42:10
- New feature: User permission system added
- Update: Route save dialog shows the file name before saving

# v1.11.25 - 2026-09-01 12:14:00
- Bugfix: User names with non-ASCII characters fail registration
```

| ID | Rule |
|---|---|
| D1700 | `python -m tools.milestone_close` writes `CHANGELOG.md` with one entry per milestone: the `New feature` lines, then the `Update` lines, then the `Bugfix` lines. Do not log a change by hand. |
| D1701 | A milestone with a done feature gives a minor version. A milestone with fixed bugs only gives a patch version. A milestone with nothing done gives no version. A plan close gives no version. The user decides a major version. |
| D1702 | The first version counts from `start_version` in `tools/project.toml`. |
| D1703 | Legacy support and migration are necessary only for an entry of `DEPLOYMENT.md`. |
| D1704 | The user writes `DEPLOYMENT.md` at each deployment. Ask the user when a change conflicts with an entry. |

```
---
version: 1.12.0
---
# Deployment

## Compatible
| Path | What must stay compatible |
|---|---|
| src/storage/schema.sql | Saved routes of version 1.x load without change |
```

## Ideas file
| ID | Rule |
|---|---|
| D1800 | The table has the columns `ID`, `Time`, `Source` and `Idea`. Only `python -m tools.ideas` writes it. |
| D1801 | `ID` is `IDEA` and a number of three digits, for example `IDEA001`. An id is never used twice, also after its row was removed. |
| D1802 | `Time` is the local date and time in the form `2026-11-14 15:30`. `Source` is `user` or `agent`. A deferred idea keeps the source of its extension under D803, including `unknown`. |
| D1803 | `Idea` has max 100 words and names what the user sees. It can hold more than one sentence. |
| D1804 | A milestone that plans an idea removes its row with the milestone id as reason. |
| D1805 | `python -m tools.ideas edit` writes the new text of an idea. The id, the time and the source stay. |
| D1806 | `ideas consolidate` previews merges and order changes before it applies them. Each merge keeps the first id of its group and every distinct requirement. Each remaining row keeps its id, time and source. |
| D1807 | During consolidation, a reference in an unclosed milestone or plan keeps the row unchanged at its position. Include drafts and the plan documents in each active worktree. |
