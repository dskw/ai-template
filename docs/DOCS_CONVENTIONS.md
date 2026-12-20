# Docs conventions

Each rule has an id. A review problem names the id.

## Writing rules
The writing rules follow ASD-STE100, Simplified Technical English.

| ID | Rule |
|---|---|
| D001 | A sentence has max 25 words. |
| D002 | Do not use a word or phrase of the blocklist in `tools/vale/styles/Project/Blocklist.yml`. |
| D003 | Write in active voice. |
| D004 | Write one instruction per sentence. |
| D005 | Use one word for one meaning. Do not use synonyms, idioms or figures of speech. |
| D006 | Use the technical names of the project: class names, tool names and protocol names. |
| D007 | A code identifier follows the naming rules of its language, not these rules. |
| D008 | A document shows a procedure with a Mermaid diagram. A diagram shows one procedure with its decision points. |
| D009 | A conventions file states rules only. Each rule has an id. An id is unique in the rule tables of the conventions files, `PROJECT_RULES.md` and the design files. A sentence of the form `Rules X to Y and Z are in <file>` names each rule of its prefix in that file. `python -m tools.rule_ids` checks both. |
| D010 | Research in `docs/research/` is input only. Text copied from it must pass the lint. The section Research file holds its frame. |

`python -m tools.docs_lint` runs Vale with the style in `tools/vale/styles/Project/` and checks the Mermaid blocks. Passive voice is a warning. `python -m tools.docs_lint text` checks a record text against its word limit before a tool writes it. The lint skips the text of a code block and a record line of the form `<id> old: <text> new: <text> <date>`. D001 skips each extensions file and each problems file.

## Lint exclusions
The docs lint covers `docs/**`, `AGENTS.md`, `.agents/**` and `CHANGELOG.md`. It excludes these paths.

| Path |
|---|
| docs/design/** |
| docs/research/** |
| docs/plans/**/evidence/** |
| docs/plans/**/tmp/** |
| docs/milestones/evidence/** |
| docs/milestones/tmp/** |
| docs/wiki/assets/** |
| docs/wiki/index.html |

## Project structure
```
/AGENTS.md                                     (agent instructions for every provider)
/CLAUDE.md, /.claude/, /.codex/, /.pi/extensions/setup-hooks.ts, /.pi/settings.json, /.pi/mcp.json  (generated provider files)
/.mcp.json                                    (generated provider file)
/.agents/skills/[NAME]/SKILL.md                (skills, the source for every provider)
/.agents/source/agents/[NAME].md               (agent definitions)
/.agents/agents/, /.agents/hooks.json          (generated provider files)
/.agents/mcp_config.json                       (generated provider files)
/.agents/cases/[NAME].md                       (rare agent procedures that load on demand)
/.agents/hooks.yaml                            (hook definitions)
/.agents/mcp.yaml                              (approved MCP servers)
/.agents/.generated/manifest.json              (list and source hash of the generated files)
/tools/                                        (Python package with every tool)
/tools/project.toml                            (project bindings, written by project-init)
/[project_tools]/                              (tools of the project, outside the setup)
/experiments/EXPERIMENTS.md                    (index of practical trials, generated)
/experiments/EXP[NNN]-[NAME]/PROJECT.md        (question, procedure, results and decision)
/.worktrees/[PLAN ID]/                         (worktree of an active plan, not committed)
/docs/CODE_CONVENTIONS.md                      (how to write code)
/docs/ARCHITECTURE_CONVENTIONS.md              (general architecture rules and the rules of the architecture file)
/docs/TEST_CONVENTIONS.md                      (how to test)
/docs/DOCS_CONVENTIONS.md                      (how to plan, record and write, and the AI setup)
/docs/REVIEW.md                                (reviewer instructions)
/docs/PROJECT_RULES.md                         (rules and review patterns of the project)
/tools/setup.lock                             (the template revision of an installation)
/docs/ARCHITECTURE.md                          (layers and structural dependencies of the project, written by tools.architecture)
/docs/MEMORY.md                                (memory index, generated)
/docs/LICENSES.md                              (outside items, their terms and their source)
/docs/IDEAS.md                                 (ideas for later milestones)
/docs/memories/MEM-[NAME].md                   (one memory per file)
/docs/design/                                  (design documents of the user)
/docs/design/PROJECT.md                        (product, platforms and stack)
/docs/research/[ID]-[NAME].md                  (one research file per question, input only, ID in D2000)
/docs/research/tmp/                            (experiments of a research outside a plan, ignored by git)
/docs/reviews/[REPORT].html                    (recurring report with a stable name)
/docs/reviews/[YYYYMMDD-HHMM]-[TITLE].html     (one-off report in local time)
/docs/reviews/[REPORT]/                        (optional data folder with the same name as the page without .html)
/docs/milestones/PROGRESS.md                   (one row per milestone, generated)
/docs/milestones/M[NNN]-[NAME].md              (one milestone)
/docs/milestones/archive/                      (closed milestones)
/docs/milestones/evidence/                     (log or reproduction per bug, written by tools.progress add-bug)
/docs/plans/M[NNN]-P[NNN]-[NAME]/plan.md       (one plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/progress.md   (one row per step)
/docs/plans/M[NNN]-P[NNN]-[NAME]/extensions.md (work found during the plan that is not in the plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/problems.md   (review problems, answers and records)
/docs/plans/M[NNN]-P[NNN]-[NAME]/evidence/     (raw output per step, written by tools.test, and per problem with a bug record)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/          (temporary files of the plan, the manual check package, deleted at plan close)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/logs/     (logs of the test tool in the worktree of the plan)
/docs/plans/M[NNN]-P[NNN]-[NAME]/tmp/research/ (experiments of a research of the plan)
/docs/milestones/tmp/                          (the manual check package of the milestone close, deleted at that close)
/docs/milestones/tmp/logs/                     (logs of the test tool outside a plan and of the timing tool, deleted at the milestone close)
/docs/milestones/tmp/audit/                    (file list, batches, read records and problems files of an audit, deleted at the milestone close)
/docs/plans/archive/                           (closed plans)
/docs/wiki/                                    (developer wiki, project content only)
/docs/wiki/README.md                           (overview of the product with the page map)
/docs/wiki/_sidebar.md                         (navigation of the starter viewer)
/docs/wiki/[GROUP]/[PAGE].md                   (developer guides in the groups of the product)
/docs/wiki/assets/                             (local images, viewer files and the offline page data)
/CHANGELOG.md                                  (versions, written by tools.milestone_close)
/DEPLOYMENT.md                                 (deployed version and compatible paths, written by the user)
```

`tools/` holds the setup tools of the template and the project bindings only. A plan never adds a tool there.
The tools of the project live in the folder of `project_tools`, which counts as code of the project.

## File formats
| ID | Rule |
|---|---|
| D100 | A file uses three shapes only: frontmatter for fields, a table for items, a record line for an event. |
| D101 | A record line is a list item of the form `<type> <ids> <date>`. Only a tool writes a record line, also each line of a `Records` section. |
| D102 | A field has one meaning and one writer. |
| D103 | The tool that reads a file validates it and names the wrong line. |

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
| D205 | Any number of milestones can have the status `draft`. A draft holds a later milestone. It has no branch and no plan, and it takes no bug report. |
| D206 | A draft gets the next free milestone id. The drafts open in the order of their ids. Only the user changes this order. |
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
| D316 | The section `Records` of a milestone file is optional. It holds the records `feature dropped`, `feature changed`, `bug dropped`, `milestone reviewed` and `edit approved`. Only a tool writes it. |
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

## PROGRESS.md
```
| Milestone | Features | Done | Bugs | Status |
|---|---|---|---|---|
| M001 map-view | 5 | 5 | 0 | closed |
| M003 route-planning | 5 | 1 | 2 | open |
| M004 offline-maps | 3 | 0 | 0 | draft |
```

| ID | Rule |
|---|---|
| D500 | The table is the only content of the file. `python -m tools.progress` writes it. |
| D501 | Dropped and migrated features count in `Features` and not in `Done`. |
| D502 | A draft stands in the table from its first commit on. |

## Plan file
```
---
id: M003-P002
milestone: M003
type: feature
features: [F02, F04]
done: [F04]
status: in progress
closed:
---
# M003-P002 Save and delete

## Steps
| Step | Feature | Text | Verification | Dependencies | Tier |
|---|---|---|---|---|---|
| S01 | F02 | Save the route from the route menu in the format of the design | TEST route_save passes | DEP-02 | deep |
| S02 | F04 | Remove a waypoint on right click | TEST route_delete passes | none | deep |

## Fix steps
| Step | Feature | Problem | Text | Verification |
|---|---|---|---|---|
| S03-fix | F02 | N07 | Return before the division when points is empty | TEST route_save passes |

## Verification
- TEST route_save passes
- TEST route_delete passes
```

| ID | Rule |
|---|---|
| D600 | `type` is `feature`, `fix` or `refactor`. A fix plan holds its bug ids in the field `bugs`, not `features`. |
| D601 | A refactor plan holds features of the type `refactor` only. A feature plan can hold a feature of the type `refactor`, and its steps stand before the steps of the other features. |
| D602 | A step of a feature of the type `refactor` is a refactor step. Its checks are existing tests of the changed code. |
| D603 | A refactor step that adds the first instance of a structure has the new test of the feature acceptance as a further check. |
| D604 | A refactor step adds no instance, so the instance rule of AR002 does not apply to it. |
| D605 | `Dependencies` holds the id of each dependency row of `docs/ARCHITECTURE.md` whose trigger the step meets, or `none`. The tools refuse an empty cell. |
| D606 | The `Verification` section of the plan lists the validation of each dependency that a step names, when it is a check. The validation of a named row goes into the `Verification` section only. The check of the step stays the test of its feature. |
| D607 | `python -m tools.step_close set-dependencies` writes the `Dependencies` cell of a step and the validations of D606. A cell that drops a named row needs `--answer`. |
| D608 | `status` is `draft`, `in progress`, `blocked` or `closed`. |
| D609 | A plan references ids of its own milestone only. |
| D610 | `python -m tools.plan_close` writes `done`: the ids whose acceptance check passed at plan close. |
| D611 | The archive holds files with content only. `plan_close` removes the empty plan files. |
| D612 | A step names the feature id or the bug id that it serves. |
| D613 | A step text has at most 40 words and each sentence has at most 25 words. The verification is one check in the form of an acceptance. |
| D614 | The verification passes after that step alone. Cut a step as one increment that the user can see. |
| D615 | In a fix plan each bug has one step. The verification is the acceptance of the bug. |
| D616 | A fix plan with a bug without a cause starts with a diagnosis. It is a research step with the question `What causes these bugs, and which bugs share a cause?`. Its step text and the task of its agent name the evidence file of each bug. The diagnosis names per bug the cause and the section of the design or of a research that the fix follows. The session then writes the fix steps with `set-text` and the user key. |
| D617 | Bugs with one cause share one fix. The first step of the group fixes the cause. Each further step adds its regression test, with a mutation run as its failing run. |
| D618 | `plan-create` searches the ideas file and the research files for the topics of the bugs of a fix plan. The step of a bug names each match. |
| D619 | Only `python -m tools.step_close add-fix` writes the `Fix steps` table. |
| D620 | When a feature has problems with the answer `user stop` in an archived plan, write them into the step texts. |
| D621 | A step with the verification `COMMAND research_check passes` is a research step. Its text is the question. It is the first step of its feature. |
| D622 | A research step adds a research file and changes no source file and no test file. The step gate refuses such a change. |
| D623 | `python -m tools.step_close set-text` writes the new text of a step that is not complete, after the approval of the user. Its record keeps the old and the new text. |
| D624 | `Tier` is optional. It names the tier of the implementor of the step. `python -m tools.plan_create commit` fills an empty cell, and `step_close start` prints it. The default is `standard` for a refactor step or a docs step, else `deep`. |
| D625 | A plan that builds or extends a tool with several outputs names them in the frontmatter field `outputs`. Its first step that is no research step starts with `Define the data model`. The plan check enforces it. |
| D626 | The data model step names the existing tool that the new outputs extend, when one holds the same kind of output. Each later step adds rows of data and the code that reads one new kind of row, never a special case per output. Project facts such as folders and program names stay in the project bindings, never in constants of a setup tool. |

```mermaid
stateDiagram-v2
    state "in progress" as progress
    [*] --> draft: plan_create start
    draft --> progress: plan_create commit
    progress --> blocked: step_close block, plan_close block
    blocked --> progress: step_close unblock, plan_close unblock
    progress --> closed: plan_close
    closed --> [*]
```

## Plan progress file
```
| Step | Feature | State | Evidence | Round |
|---|---|---|---|---|
| S01 | F02 | complete | evidence/S01-test.txt | 1 |
| S02 | F04 | blocked | evidence/S02-test.txt | 2 |
```

| ID | Rule |
|---|---|
| D700 | `State` is `open`, `in progress`, `complete` or `blocked`. `python -m tools.step_close` writes it. Each state other than `open` stands in bold. |
| D701 | `Evidence` names the file that holds the raw output of the step. |
| D702 | `Round` is the review round in which the step got its state `complete` or `blocked`. A deferral under D1001 has round `0`. |

```mermaid
stateDiagram-v2
    state "in progress" as progress
    [*] --> open
    open --> progress: step_close start
    progress --> complete: step_close close
    progress --> progress: step_close revert
    progress --> blocked: step_close block
    blocked --> progress: step_close unblock
    complete --> [*]
```

## Extensions file
```
| ID | Extension | Source | Decision | Detail |
|---|---|---|---|---|
| E01 | Export a route as GPX | user | feature | M003 |
| E02 | Undo for the waypoint delete | agent | dropped | Deferred to IDEA007 |
| E03 | Zoom to the route after load | unknown | | |
```

| ID | Rule |
|---|---|
| D800 | Each project entry needs a user decision before plan close. Use `feature`, `refactor` or `dropped`. Record verified shared findings as `dropped` with the issue number. `feature` and `refactor` hold the milestone id in `Detail`. `dropped` holds a reason of max 40 words. |
| D801 | `refactor` is the decision for a structural extension. It becomes a feature of the type `refactor`, which a refactor plan or the plan of the next instance implements first. |
| D802 | Add an approved feature with `python -m tools.progress add-feature`. For a deferred idea, pass the extension id to `idea-add`. Record `dropped` with the idea id in the reason. |
| D803 | Record who first raised each need in `Source`. Use `user` for a user request and `agent` for an independent discovery. The writer and the approval have no effect on the source. Keep it through close and archive. Read an older entry without a reliable source as `unknown`. Add the column on the next edit. Count only `agent` as an agent discovery. |

## Problems file
```
## Problems
| ID | Step | Round | Severity | Rule | Topic | Location | Trigger | Class | Fix | Evidence | Cause | Answer | Check |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| N01 | S01 | 1 | Important | C002 | empty input | src/route/draw.py:88 | A route with zero points | Every caller of draw() | Return when points is empty | evidence/N01.txt | fixed 3f2a91c | confirmed |
| N02 | S01 | 1 | Nit | C005 | helper | src/route/save.py:12 | The helper has one caller | save.py only | Move the helper inline | | closed intentional The design names the helper | confirmed |
| N03 | plan | 1 | Pre-existing | C002 | zoom limit | src/map/view.py:40 | Zoom below zero | view.py only | Clamp the zoom | evidence/N03.md | bug B03 | |

## Records
- step started S01 3f2a91c0d1e2 2026-11-10
- step reviewed S01 0 review security 2026-11-10
- review completed S01 1 aabbccddee11 review 2 N01 N02 2026-11-10
- review completed S01 1 aabbccddee11 security 0 2026-11-10
- approved S01 77aa01b2c3d4 2026-11-10
- plan reviewed 2 review 2026-11-11
- review completed plan 1 aabbccddee22 review 1 N03 2026-11-11
- review passed 9c1d22e3f4a5 aabbccddee22 2026-11-11
```

| ID | Rule |
|---|---|
| D900 | The reviewer writes its problem blocks into a file in the `tmp/` folder of the plan. `python -m tools.step_close import-problems` imports them, and `add-problem` adds one row. `Step` is a step id or `plan`. |
| D901 | Only the problem commands of `python -m tools.step_close` write the problems file. They validate each cell and commit at once. |
| D902 | The implementor writes `Answer` with `python -m tools.step_close answer-problem`. Use `fixed <commit>` or `closed <category> <reason>` with a category from D903. The usage names each other form. |
| D903 | Use `wrong` for a missing trigger. For `intentional`, cite the design or convention. For `prevented`, name what prevents the trigger. For `immaterial`, explain why the real difference violates no obligation and has no credible consequence. Keep unresolved defects and risk decisions on the usual path. |
| D904 | In a later round the review skill writes `Check` with `python -m tools.step_close check-problem` for each problem of the round before: `confirmed`, `re-raised <trigger>` or `carried <id>`. |
| D905 | A gate treats a problem with `carried <id>` as closed when the row with that id has an answer and the check `confirmed`. |
| D906 | The main session resolves each `Pre-existing` problem by cause at plan close. A path or `Setup:` prefix alone decides nothing. Use `bug <id>` for a product defect or `project <type> <detail>` for a local rule, binding or feature. Follow project approvals. Use `setup-finding` for the shared part only and answer `finding #<number>` after verification. Report the GitHub link. A pending draft leaves the answer open. Historical references remain readable. |
| D907 | `Topic` holds one or two words for the subject of the failure. A problem with the subject of an earlier problem takes its topic. |
| D908 | Before each fix the implementor independently checks the trigger, design and impact under Procedure in `docs/REVIEW.md`. A closure under D903 needs no fix or test. Reopen or carry an `immaterial` difference only when the new trigger shows new impact evidence or an overlooked requirement. |
| D909 | A tool writes the answers `reverted`, `user <text>` and `fix <step>`. |
| D910 | `Evidence` links the record of a problem that names a bug that a run can show. The review skill writes it with `python -m tools.step_close add-evidence`. |

| Record | Writer |
|---|---|
| `step started <step> <hash>` | `step_close start` |
| `step reviewed <step> <prior row count> <scopes>` | `step_close review` |
| `review deferred <step> <revision> <reason>` | `step_close review` |
| `review restarted <target> <round> <prior row count> <scopes>` | `step_close review`, `plan_close reviewed` |
| `review completed <target> <round> <revision> <scope> <count> <problem ids>` | `step_close complete-review` |
| `step reverted <step>` | `step_close revert` |
| `step blocked <step> <problems>` | `step_close block` |
| `step unblocked <step> old: <answers> new: <answer>` | `step_close unblock` |
| `text changed <step> old: <text> new: <text>` | `step_close set-text` |
| `dependencies removed <step> old: <ids> new: <ids>` | `step_close set-dependencies` |
| `fix added <step> <problem>` | `step_close add-fix` |
| `approved <step or close> <hash>`, `rejected <step or close> <hash>` | `approve` |
| `manual passed <id> <check> <hash>`, `manual failed <id> <check> <hash>` | `step_close close`, `plan_close check` |
| `on demand passed <id> <check> <hash>`, `on demand failed <id> <check> <hash>` | `test --step`, `plan_close check`, `milestone_close check` |
| `plan manual passed <check> <hash>`, `plan manual failed <check> <hash>` | `plan_close check` |
| `milestone manual passed <feature> <check> <hash>`, `milestone manual failed <feature> <check> <hash>` | `milestone_close check` |
| `bug verified <bug>` | `plan_close verify-bug` |
| `bug verified withdrawn <bug>` | `plan_close unblock`, `progress drop-bug` |
| `tuning done` | `plan_close tuning` |
| `plan reviewed <prior row count> <scopes>` | `plan_close reviewed` |
| `document reviewed` | `plan_create reviewed` |
| `review passed <hash> <revision>` | `plan_close review-passed` |
| `plan blocked <problems>` | `plan_close block` |
| `plan unblocked <choice> <id> old: <answers> new: <answer>` | `plan_close unblock` |
| `plan stopped <ids> reason: <reason> old: <answers>` | `plan_close stop` |
| `edit approved <reason>`, also in a milestone file | `approve <plan or milestone> edit` |

## Step execution
```mermaid
sequenceDiagram
    participant I as Implementor
    participant T as Tools
    participant R as Reviewer
    I->>T: step_close start
    I->>I: implement the step
    I->>T: test with --step
    T-->>I: evidence file
    alt D1001 permits deferral
        I->>T: step_close review
        T-->>I: record revision and reason for plan review
    else full step review
    loop max 3 rounds, a further round only after an Important or a re-raised problem
        I->>T: step_close review
        I->>R: diff, plan diff, evidence, notes
        R-->>I: problems or zero problems
        I->>T: step_close complete-review for each scope
        I->>I: answer each problem
    end
    end
    alt Important problem open after the last round
        I->>T: step_close revert, then one new attempt
        I->>T: step_close block after the second attempt
    else all problems answered
        I->>T: approve, when an approval path changed
        I->>T: step_close close
        T-->>I: step gate, then the commit
    end
```

| ID | Rule |
|---|---|
| D1000 | Prove a step with output. `python -m tools.test` writes the evidence, not the agent. |
| D1001 | Each step gets a full review in a fresh context by default. Only an isolated text change under Risk in `docs/REVIEW.md` can defer its review to the plan review. The record names the implementation commit and the reason. A later change requires a full step review. All checks and approvals still apply. |
| D1002 | Give the reviewer notes of max 10 lines on why the change has this form. |
| D1003 | Answer each problem. A step has max 3 review rounds. A further round runs only when the round before posted an `Important` problem or a check re-raised a problem. A fix of documents only gets the check of the main session, not a round. |
| D1004 | A later round reviews the new diff and the answers of the round before. A `Nit` of the last round needs no check. |
| D1005 | An `Important` problem that round 3 posts gets one short check of its fix. An `Important` problem that round 3 or the short check re-raises is open. Revert the step and use a different approach. |
| D1006 | A step has one new attempt. After the second attempt fails, block the step and ask the user. The user can also accept the open problem of a step in progress: `step_close unblock` writes the decision of `--answer`, and the step goes on. |
| D1007 | No other step starts while a step has the state `blocked`. |
| D1008 | The agent commits during a step as often as necessary, with a message of its own. A tool commits each of its own state writes at once. |
| D1009 | A delegated agent first compares its directory with the worktree of its task, then reads the memory index. It follows each memory whose readers name it or `all`, like the main session. |
| D1010 | A memory of the types user and feedback adds its conditions to each skill step that it touches. A skill step never overrides such a memory. |
| D1011 | Tuning requests of a manual check belong to the step of the check, also when they touch an earlier step of the feature. |
| D1012 | The `implementor` agent writes the code and the documents of a step in a fresh context. The main session runs the tools and reads the reports. |
| D1013 | In a research step the `researcher` agent takes the place of the implementor. The document review of the research file is the review of the step. |
| D1014 | A step revert keeps the commits outside the step: memories, setup findings, milestone files and other plans. It names each kept commit. |
| D1015 | A bug that sits in a test has a mutation run as its failing run. `python -m tools.test <name> --mutation <patch> --step <step>` is the only way of a mutation run. The patch breaks the behavior that the test guards. No commit holds it. |
| D1016 | Start the step before the first write to a source or test folder. The pre-commit check rejects such a change while a plan is active and no step is in progress. |
| D1017 | A step or plan review starts at the commit that records its round and required scopes. Each scope needs a separate verdict for that revision, also for zero problems. The tool links the new problem ids to each verdict. A later round, a step close and a plan pass require every verdict. A change outside review records and recorded fixes requires a new review of the same round. A start without scopes also requires a restart. |
| D1018 | A step that touches a trust boundary of `[security]` gets a security review in round 1, next to its step review. `python -m tools.security scope <start commit>` names the touched boundaries. A change of a manifest of the dependency list touches a boundary too. A step without such a change, for example a shader change, gets no security review. |

## Plan close
```mermaid
flowchart TD
    sync[Worktree: plan_close sync] --> wiki[Wiki update, committed]
    wiki --> review[review-plan]
    review --> important{Important problem open after the last round?}
    important -->|no| passed[plan_close review-passed]
    important -->|yes| existing{Fix step for this rule exists?}
    existing -->|no| fix[step_close add-fix, then step-run]
    fix --> review
    existing -->|yes| block[plan_close block, ask the user]
    block --> choice[accept, drop or stop]
    choice --> passed
    passed --> merge[Main repository: plan_close merge]
    merge --> green{Checks and tests pass on the merged tree?}
    green -->|no| review
    green -->|yes| writes[Agent writes of the close, committed]
    writes --> approve[approve close, when an approval path changed]
    approve --> close[plan_close]
    close --> gate{Plan gate}
    gate -->|fail| writes
    gate -->|pass| done[Archive, remove the worktree and the branch]
```

| ID | Rule |
|---|---|
| D1100 | The agent writes of the close run in the main repository. They are: memory consolidation, tuning, extension decisions, the bug reports of the plan, bug verification and dependency proposals. |
| D1101 | Run `python -m tools.plan_close check` after the merge. It records the manual acceptance checks. |
| D1102 | The plan review is the last change of the worktree. It follows the sync and the wiki update. A plan needs it for any source change, test change or deferral under D1001. |
| D1103 | `python -m tools.plan_close sync` merges the milestone branch into the plan branch. After a merge with a conflict the plan needs a plan review of that state. |
| D1104 | `python -m tools.plan_close merge <plan>` tags the plan branch, syncs it when necessary and makes the squash commit `Plan merged:`. One plan is in close at a time. |
| D1105 | The milestone tables and `PROGRESS.md` belong to the main repository. In a worktree, the progress check skips them. The plan merge rewrites them on the merged tree and stages them before its checks. |
| D1106 | The writes of the close after the merge change no source file and no test file. The plan gate refuses such a change. |
| D1107 | Round 1 of the plan review starts with a run of the whole suite and of each `COMMAND` check of the `Verification` section in the worktree. A test that fails there or at the plan merge goes into the task of the plan review. The review posts it as an `Important` problem, and a fix step carries the fix. |
| D1108 | A failing acceptance check does not block the plan close. An acceptance command without a binding is a failing check. The feature stays `in progress`. |
| D1109 | The plan review has max 3 rounds, a further round only after an `Important` or a re-raised problem, and the short check of D1005. An `Important` problem open after that gets a fix step. |
| D1110 | A fix step runs under the step rules. The plan review runs again after it. |
| D1111 | Each rule id gets max one fix step per plan close. After that, block the plan and ask the user. |
| D1112 | The user chooses `accept`, `drop` or `stop` for a blocked plan. `accept`: the tool closes the problem with the reason of the user. Run `bug-report` for it. `drop`: the tool drops the feature or the bug. The plan closes without that id in `done`. `stop`: `python -m tools.plan_close stop` closes the plan with its complete steps. Each id with an open step stays open in the milestone, and the next plan reads the open problems. A block is only for an open `Important` problem. |
| D1113 | Round 1 of the plan review runs the security review once on the whole plan diff, when `python -m tools.security scope` with the `Plan created:` commit names a trust boundary. |

## Tuning
| ID | Rule |
|---|---|
| D1200 | The implementor owns the tuning. Run `python -m tools.plan_close tuning` in the main repository after the merge. |
| D1201 | The tuning prints a topic only when three plans or more of the open milestone hold it as an `Important` problem. For such a topic, first decide whether it is a rule on how to work or a coupling of two systems under AR010. Only a coupling can become a dependency. Then weigh a change of a present rule, a review pattern under D1206, a dependency or a research on the cause. A refactor feature is a possible result of that research. |
| D1202 | A rule id closed as `wrong` or `intentional` twice and confirmed: remove the pattern, or add the intent to a rule, under D1206. |
| D1204 | A bug with the source `user` in a `done` feature: add one review pattern under D1206. |
| D1205 | Show project tuning changes to the user with the extension decisions. Apply them after the user agrees. |
| D1206 | The tuning adds a line for a project topic to `PROJECT_RULES.md` with the approval of the user. A general topic, also a blocklist word, goes to `setup-finding`. It never changes a skill or an agent definition. The skill `review-pattern` writes each change of a review pattern. |
| D1207 | `REVIEW.md` and the conventions files hold no content of the project, such as its entities or its mechanics, outside the tables of `project-init`. `PROJECT_RULES.md` holds it. A tuning line for a project topic goes into that file, into a dependency, or nowhere. |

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

## Gates
A gate runs its checks itself. A gate failure names the missing item.

| Gate | Tool | Conditions |
|---|---|---|
| Step | `step_close close` | The milestone tables hold the id of the step. Each required scope has a completed verdict. Each problem has an answer. No `Important` problem is open. The plan changed no setup path. An approval covers the approval paths. The verification, `tools.check` and each test file that the step changed pass. The evidence file exists. A research step added a research file and changed no source or test file. |
| Plan merge | `plan_close merge` | The worktree is clean. The plan branch holds the tip of the milestone branch. Each step is complete. Each problem has an answer. When D1102 requires a review, the newest own commit of the plan is the `Review passed:` commit. Only a sync without a conflict follows it. On the merged tree, `tools.check`, the whole suite and each `COMMAND` check of the `Verification` section pass. They run in new processes of the tools of the merged tree. |
| Plan | `plan_close` | The work tree is clean. No source or test file and no setup path changed after the `Plan merged:` commit. Each step is complete. Each problem has an answer. The tuning ran. Each extension has a decision. An approval covers the approval paths of the close. The memory lint, `tools.progress`, `tools.licenses` and `tools.check` pass. When the `Plan merged:` commit changed a manifest of `[security]`, the dependency audit passes. |
| Milestone | `milestone_close` | A milestone review record exists. Each feature is `done` or `dropped`. The `Bugs` table is empty. Each plan is in `archive/`. Each acceptance check of a `done` feature passes. `tools.progress`, `tools.licenses` and the whole suite pass. |

| ID | Rule |
|---|---|
| D1400 | A step of a dropped feature or a dropped bug is not necessary for a gate. |
| D1401 | A premature close accepts open features. The tool sets them to `migrated`. |
| D1402 | The reviewer result never replaces a user approval. |

## Approval records and write protection
| ID | Rule |
|---|---|
| D1500 | The protected paths are in `docs/REVIEW.md`: the setup paths and the approval paths. |
| D1501 | A step that changes an approval path needs `python -m tools.approve <plan> <step>` before the step gate. A plan close that changes an approval path after the merge needs `python -m tools.approve <plan> close` before the plan gate. |
| D1502 | Commit before the approval. The record holds the `HEAD` hash. A later change to an approval path invalidates it. |
| D1503 | Ask the user in the chat first, and wait for the answer. A request for a change is not its approval. Then pass the answer with `--answer`. Never answer for the user. A delegated manual check gets `--by agent`. |
| D1504 | A command that changes or loosens a decision of the user takes `--answer`. The permission rule on `--answer` is the user key. It stays as it is, in each permission mode. |
| D1505 | A state of a step blocks one command only: a complete step takes no new text. An `unblock` and a drop take the reason of the user as the value of `--answer`. |
| D1506 | The bash guard of `agent_guard` refuses a command that holds `--answer` and a second command, also in the main session. Only a leading `cd <folder> &&` may stand before it. |
| D1507 | Where the provider has a permission rule for it, the provider asks the user before each command that holds `--answer`. It asks too before a command that names the variable of a tool commit, and an agent never sets that variable. The same holds for a command that imports a module of the tools into a line of code. The user can approve such a command for a repair by hand. |
| D1508 | A milestone file and a plan file are editable while `status` is `draft`. After that, `python -m tools.approve <plan or milestone> edit` opens the file for the next commit. |
| D1509 | After the creation commit, each write to a milestone file, `plan.md`, `progress.md` and `PROGRESS.md` goes through a tool. The commit check of `python -m tools.check` refuses each other commit of such a file. |
| D1510 | Never delete, rename or move a milestone file, a plan folder or an archive entry by hand. |
| D1511 | Never edit a generated file. Edit the source and run the generator. |
| D1512 | Write only inside the repository. A temporary file goes into `docs/plans/<plan>/tmp/`, `docs/research/tmp/` or `docs/milestones/tmp/`. For an experiment use only its own `tmp/`, including for child processes. |
| D1513 | Outside the repository, the pre-write hook allows only the user folder of the provider. The bash guard of `agent_guard` refuses a path outside the repository in a command of an agent. |
| D1514 | The bash guard of `agent_guard` allows the folders of `toolchain_folders` and `dependency_source`. It checks the paths of an agent only. The rule of D1506 holds for the main session too. |
| D1515 | An agent reads a dependency only in the folder that `python -m tools.project source` prints, never in a folder of the user account. It never asks for a permission to read outside the repository. |
| D1516 | The pre-write hook and `agent_guard` judge the work of an agent against the root of its path. |
| D1517 | A plan never changes a setup path. The step gate and the commit hook refuse such a change on a plan branch, also with an approval. A need for a setup change goes to `extensions.md` with the prefix `Setup:`. |

## Commits
The tools make these commits. The agent never makes them by hand.

| Commit message | Tool |
|---|---|
| `Project initialized`, `Project updated` | `project init`, `project update` |
| `Milestone drafted: M004`, `Milestone draft removed: M004` | `milestone_create commit`, `milestone_create remove` |
| `Milestone created: M003` | `milestone_create open`, `milestone_close migrate` |
| `Plan created: M003-P002` | `plan_create commit` |
| `Step started: M003-P002 S01`, `Step reviewed:`, `Step blocked:`, `Step unblocked:`, `Fix step added:` | `step_close start`, `review`, `block`, `unblock`, `add-fix` |
| `Problem added: M003-P002 N01`, `Problem answered:`, `Problem checked:` | `step_close add-problem`, `answer-problem`, `check-problem` |
| `Evidence: M003-P002 S01`, `Evidence: M003-P002 N03` | `test --step`, `step_close add-evidence` |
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
| `Manual check recorded: M003-P002 S01` | `step_close close`, for a failed manual check |
| `Manual check recorded: M003 F01` | `milestone_close check` |
| `Plan closed: M003-P002` | `plan_close` |
| `Version: 1.12.0` | `milestone_close`, on the milestone branch |
| `Milestone closed: M003 1.12.0` | `milestone_close`, on the milestone branch and as the squash commit on the main branch |

| ID | Rule |
|---|---|
| D1600 | No tool pushes, pulls or fetches. The user pushes. |
| D1601 | The main branch holds the closed milestones. Its name is `main_branch` in `tools/project.toml`. It gets one commit per milestone: `Milestone closed: M003 1.12.0`, the goal and the done, dropped and migrated features. |
| D1602 | Each milestone has one branch, for example `milestone/M003-route-planning`. Each commit of the milestone is on it. |
| D1603 | Each plan has one branch from the milestone branch, for example `plan/M003-P002`. The milestone branch gets the commits `Plan merged:` and `Plan closed:` per plan. |
| D1604 | The tag `closed/<plan id>` keeps the commits of a plan branch, the tag `milestone/<id>` those of a milestone branch. The user pushes the tags. |
| D1605 | A tool stops on the wrong branch, on a detached `HEAD`, or during an open merge or rebase. |
| D1606 | Resolve a merge conflict of the milestone close, run `git add`, then run the tool again. |
| D1607 | The commits of the milestone branch stay on that branch until the tool deletes it. A tool reads the history of the main branch for no state. |
| D1608 | Each active plan has one worktree, and the plan close removes it. Do not create a different worktree unless the user asks. |
| D1609 | A commit message holds no `Co-Authored-By` line. |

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
`docs/IDEAS.md` holds the ideas for features of later milestones that no milestone plans yet.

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

## Licenses file
`docs/LICENSES.md` records sources, versions and terms. See `tools/LICENSES.md` for the inventory format and notice checks.
The tool accepts older six-column files and reports unknown scope, use and payment.

```
| Item | Source | License | Author | Attribution | Condition | Version | Scope | Use | Paid |
|---|---|---|---|---|---|---|---|---|---|
| map-tiles | https://example.org/map-tiles | CC-BY-4.0 | Example Maps | Map data by Example Maps | | 1 | game | commercial | no |
```

| ID | Rule |
|---|---|
| D1900 | An outside item is a library, an asset or a code pattern that the project did not make. `Item` is its name in the manifest, or its path. |
| D1901 | Record each item outside the free list and each asset in the configured globs. Record other items with credits or conditions too. |
| D1902 | `Attribution` holds the text that the license asks for. `Condition` holds each other condition of the license or of the terms. |
| D1903 | Check each generator, model and input where the generation runs. Record the terms that apply to the output in the project that ships it. |
| D1904 | The terms of a model or a tool can set a condition beyond the license name. An example is a free license that ends above a limit of revenue or users. A source with such a condition counts as outside the free list. Its row holds the condition. |
| D1905 | `python -m tools.licenses` reads the license of each dependency of the manifests. It lists each dependency with a license outside the free list that has no row. |
| D1906 | The plan gate and the milestone gate run the license tool. An item that it lists gets its row, or the user removes the item. |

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

## Architecture file
The rules of `docs/ARCHITECTURE.md` and the general architecture rules are in `docs/ARCHITECTURE_CONVENTIONS.md`.

## Local memory
```
---
type: feedback
readers: implementor reviewer
source: M003-P002
modified: 2026-11-06 14:30
valid-until: milestone M004
---
# Use pnpm, not npm
npm install rewrites the lockfile and breaks CI.
```
Index line: `- [feedback] [implementor reviewer] MEM-use-pnpm: Use pnpm, not npm (valid until milestone M004)`

| ID | Rule |
|---|---|
| D2300 | `type` is `user`, `feedback`, `project` or `reference`. `source` is a plan id or `user`. |
| D2301 | The title is the index summary. It has max 12 words. |
| D2302 | An entry has max 15 body lines, one fact and ASCII characters only. |
| D2303 | The index has max 100 lines. `python -m tools.memory_index` writes it. |
| D2304 | `memory-save` sets `modified` to the date and the time on each write or confirmation. An entry from before the time keeps its date. |
| D2305 | An entry is stale when `modified` is before the `closed` date of the fifth most recent archived plan. |
| D2306 | `memory-consolidate` runs at each plan close and when the index is over its limit. It deletes each entry that is past its end. |
| D2307 | The memory feature of each provider stays off. |
| D2308 | The optional field `valid-until` names the end of an entry. The memory lint checks its form and names each entry past its end. It is a duration such as `5min`, `2h` or `1d` from `modified` (needs a time) or a date (holds to the end of its day). It is also a date with a time, `milestone <id> [<id> ...]` or `plan <id> [<id> ...]` (ends when the last closes). |
| D2309 | The optional field `readers` names the readers of an entry: `main`, `implementor`, `reviewer`, `researcher`, or `all` alone. The default is `main`. The index line names the readers, and the memory lint checks the field. |
| D2310 | The optional field `inject: full` makes the session start show the body of an entry under its index line. An entry takes it when its rule must win over a harness reminder or a habit of the agent. The memory lint allows max three such entries. |

## Developer wiki
| ID | Rule |
|---|---|
| D2400 | Write for a developer who needs to run, change and diagnose the product. Keep agent procedures, proposals and review history out of the wiki. |
| D2401 | Lead an explanation with a user goal, a decision and its consequence. Follow one example through triggers, state changes and handoffs. Name each decision owner and path (AR001). Explain what must stay true, why and what breaks otherwise. Link to the change and its exercise. Use tests as evidence. |
| D2402 | Choose groups by reader task. Keep useful domain groups and nested pages. The project keeps its reader brief in `docs/design/WIKI.md` or existing local guidance. |
| D2403 | Cover setup through the first visible success, a repository tour, architecture and key flows, build, run, tests and debugging. Explain what each test environment proves and misses. Include privacy, operations and release procedures where the product needs them. |
| D2404 | Distinguish authoritative data, derived state and caches. Identify writers and units. Explain compatibility, concurrent changes, interruption, recovery and degraded operation where relevant. Algorithm and evaluation pages give inputs, assumptions, a reproducible case, measurements, interpretation and limits. Integration guides explain actual responses, error mapping and retries. |
| D2405 | Choose the form by question. Explain why, teach a first success, guide a change, list a contract or diagnose a symptom. Keep repeated checks, staged prerequisites and failure tables in shared procedures. |
| D2406 | A change recipe names the entry point, affected producers and consumers, compatibility constraints, edits, test or manual exercise and expected result. Link to shared procedures. For each symptom, distinguish causes by observable evidence. Give the fix and a check for recovery. |
| D2407 | Introduce the product, its parts and terms in `README.md`. Map learning, changing and diagnosing to distinct tasks and guides. Distinguish current behavior from examples, prototypes and plans. Document only commands that the repository supports. |
| D2408 | Each page must be reachable from the overview. The starter viewer lists each page once in `_sidebar.md` with paths from the wiki root. Keep existing navigation and working URLs. Link only to local targets inside the wiki or to external web URLs. Check that offline and HTTP views reach the intended article and heading or local asset. |
| D2409 | For mutable defaults, name the field or constant, its source, meaning and effect. Omit the current value. Give exact protocol codes, units, compatibility limits, examples and measurements when necessary. Cite the contract or measurement conditions. Review number warnings from `python -m tools.docs_lint` in context. |
| D2410 | Extend the existing article first. Explain a fact in detail once. Link related systems, consolidate repeated advice and update navigation for new topics. |
| D2411 | Show navigation, controls by state and visible results. Explain a decisive cue and the confusing alternative in text. Use a still for layout, matching views for transitions, a timeline for timing or a diagram for branches. Use text alone when it suffices. |
| D2412 | Link wiki pages and assets relative to the article. Teach essential outside material locally. Cite a repository path and section or a verified source URL. Name relevant symbols, tests and contracts. Distinguish observations and limits. The design and code remain authoritative. |
| D2413 | The project owns its brief, articles, images, viewer and exports. Preserve local checks through command bindings. Never overwrite authored files during generation or upgrades. For current behavior use approved captures of the actual build. Label mockups, reference art, staged states and separate sessions. Exclude sensitive data and unrelated files. |
| D2414 | `python -m tools.build_wiki_bundle` refreshes offline page data. Its `check` verifies navigation, viewer destinations, images, declared capture metadata, references, diagrams and generated data. Use `links` for migration. List external names in `wiki_names` of `tools/project.toml`. |

Run `python -m tools.build_wiki_bundle open`, or run `python -m http.server 8000 --directory docs/wiki`.

## Agent tasks
| ID | Rule |
|---|---|
| D2500 | An agent task holds the goal, an invocation marker and the items that the agent cannot read itself. These are the scope, the round, the worktree, the plan folder, the step or the problems, the start commit and the evidence path. The task also holds the design sections and research files that no plan file names. It holds the decisions of the user that no memory holds yet, and tool output that the agent cannot produce. |
| D2508 | A session uses one provider. Each excerpt worker receives one numbered input and a request marker. It runs no tools. The session validates its output. Only a full reviewer can file a review problem. |
| D2509 | Derive progress from Git, plan rows, evidence and review records. Never rely on a previous session or its temporary files. Reconcile interrupted operations before a new write. |
| D2505 | An agent task names no file and no fact that its agent definition reads itself. Examples are the memories, the conventions, the step row, the dependency rows and the plan commit. Each skill that starts an agent follows this rule. |
| D2506 | An agent runs each build and each test in the foreground with the longest timeout of its shell tool. When a tool prints `still running`, the agent calls the `wait` mode of that tool until it prints the result. The agent never ends its turn while a run of its worktree is active. |
| D2507 | An agent task ends with the report as the final text. The stop hook of `agent_report` refuses while a run of the worktree is active or the worktree holds an uncommitted change outside `docs/research/`. It skips uncommitted changes for read-only excerpt workers and agents whose `edit_allow` holds only temporary folders. A stop that passes saves the final text in `tmp/reports/` of the plan folder, else of `docs/milestones/tmp/`. |
| D2501 | An agent task holds no implementation step and no test instruction. These are the files to change, a value that no source states, the tests to write or run, test bounds and mutation runs. |
| D2502 | The agent derives the work from the sources and the conventions. An exception needs an explicit request of the user for that task. |
| D2503 | Each agent definition and each skill with a need of its own has a model tier. A tier names the need, never a product. `[models]` of `tools/project.toml` binds the model of each tier per provider. |
| D2504 | An agent start runs on the tier of its agent definition. A skill names the tier of an agent start that needs a different one, and the main session passes the model of that tier. A review start prints the tier of its round. A first step review runs on `deep` when its diff changes a folder of `code_folders`, else on `standard`. A later round and a short check run on `standard` when the fixes changed such a folder, else on `light`. The first plan review runs on `deep`. |

| Tier | Need | Examples |
|---|---|---|
| `light` | A mechanical task that follows a tool or a fixed form | The progress overview, wiki link repairs, search sub agents, later review rounds and short checks after a fix without code |
| `standard` | A bounded judgment on a known scope | Short checks and later review rounds after a fix of code, first reviews of a diff without code, plan drafts, the fixes of `Nit` problems |
| `deep` | A judgment on an open scope | First reviews, research, code steps, model work |

## Skills, agent definitions and AGENTS.md
| ID | Rule |
|---|---|
| D2600 | Read the whole file before a change. |
| D2601 | Adjust before you extend. Change the sentence, step or rule that covers the subject. Add a sentence only when no existing sentence covers the subject. |
| D2602 | Remove what the change makes obsolete in the same edit. Two statements on one subject never stay. |
| D2603 | The file describes the procedure as it is now. It holds no past decision and no reason for a past change. Never append a note, an exception, a reminder or a history line. |
| D2604 | A skill or an agent definition holds no project content: no milestone, plan, bug or problem id, no date, no version, no product term. |
| D2605 | A fact about the project lives in `docs/design/`, `tools/project.toml`, a memory or a conventions file. The skill names that place. A skill names no mode, tool or argument of the project. |
| D2606 | An agent prompt states the role, the input, the procedure and the output. It does not prescribe a decision that the agent can make. |
| D2607 | `AGENTS.md` holds the sections Project, Conventions, Status, Skills, Agents, Memory and Language. A rule longer than one line moves to a conventions file. |
| D2608 | A setup file has no size limit. `python -m tools.check sizes` prints bytes per conventions file, skill and agent definition, and totals per group. Use `--since <commit>` for changes and `--ref <commit>` for a revision. Only the template adds `Template growth` to each commit. It compares the staged tree with its parent and lists rule changes by id, source counts and size changes. |

## Tools
Each tool runs as `python -m tools.<name>`, a tool of the project as `python -m <project_tools>.<name>`. Each tool prints its usage on a call with wrong arguments. The usage names the selftest of a tool.

| Tool | Purpose |
|---|---|
| `local_status` | Checks local model identity or broker availability on request. |
| `benchmark` | Reports agent measurements and reads local Codex usage events. |
| `reports` | Builds the recurring milestone report and one-off pages. See `tools/REPORTS.md`. |
| `routing` | Selects workers within the current provider and records each request. |
| `workers` | Prepares bounded excerpts and checks worker reports. |
| `setup_finding` | Checks releases and issues, files shared findings with labels and verifies the destination. |
| `setup_update` | Checks a release, updates the installation, runs each migration and resolves a pending one. |
| `migrate` | Checks and repeats the migration scripts of the installed release. |
| `project_takeover` | Previews and installs a trusted release in an existing repository before project initialization. |
| `setup` | Installs hooks, packages, the wiki bundle and provider files. Previews and restores approved project tools on request. |
| `provider` | Generates and checks the provider files of `.agents/` and `AGENTS.md`. |
| `agent_report` | Hooks of an agent task: refuses a background build and holds a stop, as D2507 names it. |
| `check` | Runs the lint, format, encoding, document, rule id, memory, provider, wiki and progress checks, and prints the setup sizes. |
| `pre_write`, `post_write` | Hook entries that block a protected write and check a changed file. |
| `timing` | Hook entries that log the duration of each tool call, and their report. |
| `agent_guard` | Hook entry that checks a call of an agent against `bash_allow` and `edit_allow`. |
| `antigravity_hook` | Hook entry of Antigravity that maps its hook input and its answer for a hook tool. |
| `project` | Validates and commits the bindings, and prints the path of the dependency sources. |
| `progress` | Writes `PROGRESS.md`, the features, the bugs and the goal, and prints the status and the overview. |
| `milestone_create` | Writes, commits, opens and removes a milestone draft. |
| `plan_create` | Creates, reviews and commits a plan, then its branch and its worktree. |
| `review_yield` | Counts the reviews and problems of the archived plans. |
| `step_close` | Makes each state change of a step and each change of the problems of a plan. |
| `plan_close` | Makes each state change of the plan close, in the worktree and in the main repository. |
| `milestone_close` | Closes, merges or migrates a milestone. |
| `approve` | Writes an approval record of the user. |
| `test` | Runs the suite, named tests or a check line, writes evidence and logs, and waits for a detached run. |
| `architecture` | Adds, changes and removes a layer row or a dependency row of `docs/ARCHITECTURE.md`, and checks the file. |
| `audit` | Hands out the audit batches, records the reads and checks the audit. |
| `memory_index`, `memory_lint` | Writes and checks the memory index and the entries. |
| `licenses` | Checks the license of each dependency against the free list. |
| `ideas` | Adds, changes, merges, reorders and removes ideas in `docs/IDEAS.md`. |
| `research` | Starts, checks and commits research files, and runs a spike. |
| `experiment` | Creates, runs, checks and closes independent experiments. |
| `check_encoding`, `fix_encoding` | Checks and repairs the encoding of the text files. |
| `rule_ids` | Checks the rule ids and the range sentences, as D009 names it. |
| `docs_lint` | Runs Vale and the content check, and checks a text against its word limit. |
| `build_wiki_bundle` | Writes and checks the offline wiki bundle. |
| `check_package` | Builds and starts the manual check package of a plan or of the milestone close. |
| `security` | Prints the security scope of a plan and runs the dependency audit. |

The formats of the provider source, the provider generation and the bootstrap are in `tools/PROVIDER.md`. Rules D2700 to D2702 and D2800 to D2802 are in `tools/PROVIDER.md`.
The project init and update and the bindings of `tools/project.toml` are in `.agents/skills/project-init/BINDINGS.md`. Rules D2900 to D2944 are in `.agents/skills/project-init/BINDINGS.md`.

## User involvement
| ID | Rule |
|---|---|
| D3000 | Ask the user for an answer of `project-init` or `project-update` and the MCP server list. Ask for a manual check or an acceptance or decision that the design does not give. Ask for approval of a protected path, a blocked step, a blocked plan and project tuning changes. Ask for project extension decisions, dropped features or bugs, the bug list of a bugfix phase and each new dependency. Ask for a premature close with the new goal, a major version and a conflict with `DEPLOYMENT.md`. |
| D3001 | Everything else runs without the user. |
