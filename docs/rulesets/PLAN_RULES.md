# Plan rules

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
security: close
security_reason: The save step reads a route file from outside the product.
features: [F02, F04]
done: [F04]
status: in progress
closed:
---
# M003-P002 Save and delete

## Steps
| Step | Feature | Text | Verification | Dependencies | Tier | Implements |
|---|---|---|---|---|---|---|
| S01 | F02 | Save the route from the route menu in the format of the design | TEST route_save passes | DEP-02 | deep | I01 B01 M01 |
| S02 | F04 | Remove a waypoint on right click | TEST route_delete passes | none | deep | I02 |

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
| D626 | The data model step names the existing tool that the new outputs extend, when one holds the same type of output. Each later step adds rows of data and the code that reads one new type of row, never a special case per output. Project facts such as folders and program names stay in the project bindings, never in constants of a setup tool. |
| D627 | `security` is `close` or `skip`, and `security_reason` gives the reason in one plain sentence of max 25 words. `plan-create` derives the value from the trust boundaries of `[security]` that the planned changes touch and from the type of data that the code reads. `close` is for a change at a boundary or of code that reads untrusted data. `skip` is for each other plan. A project with a boundary or a manifest needs both fields at the plan commit. A plan without the field counts as `close`. The document review of the plan checks the value against its reason and the steps. |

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

## Implementation file
```
# Implementation

## Changes
| ID | Module or file | Change |
|---|---|---|
| I01 | src/route_store.py | Save and load a route in the format of the design |
| I02 | src/route_menu.py | Remove a waypoint on right click |

## Boundaries
| ID | Module | Owns | May call |
|---|---|---|---|
| B01 | route_store | The route file format | none |

## Messages
| ID | From | To | Message or event | When |
|---|---|---|---|---|
| M01 | route_menu | route_store | save_route | The user picks Save |

## Later changes
| ID | A developer must be able to change | Where |
|---|---|---|
| L01 | The route file format | route_store |
```

| ID | Rule |
|---|---|
| D3100 | `plan-create` writes `implementation.md` into the plan folder before the steps. `python -m tools.plan_create start` creates it with empty tables. |
| D3101 | The file holds the tables `Changes`, `Boundaries`, `Messages` and `Later changes` as above and no prose. Ids are `I01`, `B01`, `M01` and `L01`, unique in the file. No cell is empty. |
| D3102 | `Changes` names where each change lives. `Boundaries` names the modules, what each owns and what it may call. `Messages` names the messages or events between modules. `Messages` can hold no row. |
| D3103 | `Later changes` names what a developer must be able to change later, and the place of that change. |
| D3104 | A fix plan and a plan whose steps all have the docs check need the table `Changes` only. Each other plan needs all four tables. |
| D3105 | A step names the ids that it implements in its `Implements` cell, separated by spaces. A research step can leave it empty. The column is optional in a plan file from before it. |
| D3106 | The plan check refuses an id in `Implements` that the file does not hold, and an id of `Changes` that no step names. |
| D3107 | The plan check refuses a missing file for a plan that is not running. A running or archived plan without the file passes. |
| D3108 | The document review of the plan covers the file. The plan review checks the code against it. |
| D3110 | A step text and a row of the file name no path under `docs/wiki`. The plan check refuses it. The wiki update of the plan close writes the pages under D2451. |
| D3109 | The file is no research file. It stays in the plan folder and goes to the archive with it. After the plan commit, only an approved edit of the plan changes it. |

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
- step reviewed S01 0 review 2026-11-10
- review completed S01 1 aabbccddee11 review 2 N01 N02 2026-11-10
- approved S01 77aa01b2c3d4 2026-11-10
- plan reviewed 2 review security 2026-11-11
- review completed plan 1 aabbccddee22 review 1 N03 2026-11-11
- review completed plan 1 aabbccddee22 security 0 2026-11-11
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
| D908 | Before each fix the implementor independently checks the trigger, design and impact under Procedure in `docs/rulesets/REVIEW_RULES.md`. A closure under D903 needs no fix or test. Reopen or carry an `immaterial` difference only when the new trigger shows new impact evidence or an overlooked requirement. |
| D909 | A tool writes the answers `reverted`, `user <text>` and `fix <step>`. |
| D910 | `Evidence` links the record of a problem that names a bug that a run can show. The review skill writes it with `python -m tools.step_close add-evidence`. |

| Record | Writer |
|---|---|
| `step started <step> <hash>` | `step_close start` |
| `step reviewed <step> <prior row count> <scopes> tier=<tier>` | `step_close review` |
| `review deferred <step> <revision> <reason>` | `step_close review` |
| `review restarted <target> <round> <prior row count> <scopes> tier=<tier>` | `step_close review`, `plan_close reviewed` |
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
| `suite passed <id> suite <hash>`, `suite failed <id> suite <hash>`, `command passed <id> <command> <hash>`, `command failed <id> <command> <hash>` | `test`, `plan_close reviewed`, `plan_close merge` |
| `plan manual passed <check> <hash>`, `plan manual failed <check> <hash>` | `plan_close check` |
| `milestone manual passed <feature> <check> <hash>`, `milestone manual failed <feature> <check> <hash>` | `milestone_close check` |
| `bug verified <bug>` | `plan_close verify-bug` |
| `bug verified withdrawn <bug>` | `plan_close unblock`, `progress drop-bug` |
| `tuning done` | `plan_close tuning` |
| `plan reviewed <prior row count> <scopes> tier=<tier>` | `plan_close reviewed` |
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
    loop max_review_rounds rounds, a further round only after an Important or a re-raised problem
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
| D1001 | Each step gets a full review in a fresh context by default. Only an isolated text change under Risk in `docs/rulesets/REVIEW_RULES.md` or the binding `review_mode = "plan"` can defer its review to the plan review. A research step and a step with a mutation run keep their step review. An approval path or a setup path in the step changes keeps it too. The record names the implementation commit and the reason. A later change requires a full step review. All checks and approvals still apply. |
| D1002 | Give the reviewer notes of max 10 lines on why the change has this form. |
| D1003 | Answer each problem. A step has max `max_review_rounds` review rounds. A further round runs only when the round before posted an `Important` problem or a check re-raised a problem. A fix of documents only gets the check of the main session, not a round. |
| D1004 | A later round reviews the new diff and the answers of the round before. A `Nit` of the last round needs no check. |
| D1005 | An `Important` problem that the last round posts gets one short check of its fix. An `Important` problem that the last round or the short check re-raises is open. Revert the step and use a different approach. |
| D1006 | A step has one new attempt. After the second attempt fails, block the step and ask the user. The user can also accept the open problem of a step in progress: `step_close unblock` writes the decision of `--answer`, and the step goes on. |
| D1007 | No other step starts while a step has the state `blocked`. |
| D1008 | The agent commits during a step as often as necessary, with a message of its own. A tool commits each of its own state writes at once. |
| D1009 | A delegated agent first compares its directory with the worktree of its task, then reads the memory index. It follows each memory whose readers name it or `all`, like the main session. |
| D1010 | A memory of the types user and feedback adds its conditions to each skill step that it touches. A skill step never overrides such a memory. |
| D1011 | Tuning requests of a manual check belong to the step of the check, also when they touch an earlier step of the feature. |
| D1012 | The `implementor` agent writes the code and the documents of a step in a fresh context, or the lead of the worktree under D2554. The main session runs the tools and reads the reports. |
| D1013 | In a research step the `researcher` agent takes the place of the implementor. The document review of the research file is the review of the step. |
| D1014 | A step revert keeps the commits outside the step: memories, setup findings, milestone files and other plans. It names each kept commit. |
| D1015 | A bug that sits in a test has a mutation run as its failing run. `python -m tools.test <name> --mutation <patch> --step <step>` is the only way of a mutation run. The patch breaks the behavior that the test guards. No commit holds it. |
| D1016 | Start the step before the first write to a source or test folder. The pre-commit check rejects such a change while a plan is active and no step is in progress. |
| D1017 | A step or plan review starts at the commit that records its round and required scopes. Each scope needs a separate verdict for that revision, also for zero problems. The tool links the new problem ids to each verdict. A later round, a step close and a plan pass require every verdict. A change outside review records and recorded fixes requires a new review of the same round. A start without scopes also requires a restart. |
| D1018 | A step gets no security review. The step review keeps its findings on credentials and unsafe input under RV605. The security review runs per plan under D1113 and per milestone under D1311. |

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
| D1102 | The plan review is the last change of the worktree. It follows the sync and the wiki update. A plan needs it for any source change, test change or deferral under D1001, and for each security review that D1113 demands. |
| D1103 | `python -m tools.plan_close sync` merges the milestone branch into the plan branch. After a merge with a conflict the plan needs a plan review of that state. |
| D1104 | `python -m tools.plan_close merge <plan>` tags the plan branch, syncs it when necessary and makes the squash commit `Plan merged:`. One plan is in close at a time. |
| D1105 | The milestone tables and `PROGRESS.md` belong to the main repository. In a worktree, the progress check skips them. The plan merge rewrites them on the merged tree and stages them before its checks. |
| D1106 | The writes of the close after the merge change no source file and no test file. The plan gate refuses such a change. |
| D1107 | Round 1 of the plan review starts with a run of the whole suite and of each `COMMAND` check of the `Verification` section in the worktree. A test that fails there or at the plan merge goes into the task of the plan review. The review posts it as an `Important` problem, and a fix step carries the fix. |
| D1108 | A failing acceptance check does not block the plan close. An acceptance command without a binding is a failing check. The feature stays `in progress`. |
| D1109 | The plan review has max `max_review_rounds` rounds, a further round only after an `Important` or a re-raised problem, and the short check of D1005. An `Important` problem open after that gets a fix step. |
| D1110 | A fix step runs under the step rules. The plan review runs again after it. |
| D1111 | Each rule id gets max one fix step per plan close. After that, block the plan and ask the user. |
| D1112 | The user chooses `accept`, `drop` or `stop` for a blocked plan. `accept`: the tool closes the problem with the reason of the user. Run `bug-report` for it. `drop`: the tool drops the feature or the bug. The plan closes without that id in `done`. `stop`: `python -m tools.plan_close stop` closes the plan with its complete steps. Each id with an open step stays open in the milestone, and the next plan reads the open problems. A block is only for an open `Important` problem. |
| D1113 | With `security: close`, round 1 of the plan review runs the security review once on the whole plan diff, when `python -m tools.security scope` with the `Plan created:` commit names a trust boundary. With `security: skip`, it runs none. The plan review of a skipped plan whose diff touched a manifest of the dependency list or a boundary with `critical = true` runs it after all. A security verdict of each round of that plan review counts. The plan merge compares the real diff with the boundaries. It refuses a plan with `security: close` that touched a boundary without a security verdict, and such a skipped plan too. The plan gate checks the same. For each other skipped plan it writes the touched boundary paths into the record `security skipped` of the milestone file. |

## Tuning
| ID | Rule |
|---|---|
| D1200 | The implementor owns the tuning. Run `python -m tools.plan_close tuning` in the main repository after the merge. |
| D1201 | The tuning prints a topic only when three plans or more of the open milestone hold it as an `Important` problem. For such a topic, first decide whether it is a rule on how to work or a coupling of two systems under AR010. Only a coupling can become a dependency. Then weigh a change of a present rule, a review pattern under D1206, a dependency or a research on the cause. A refactor feature is a possible result of that research. |
| D1202 | A rule id closed as `wrong` or `intentional` twice and confirmed: remove the pattern, or add the intent to a rule, under D1206. |
| D1204 | A bug with the source `user` in a `done` feature: add one review pattern under D1206. |
| D1205 | Show project tuning changes to the user with the extension decisions. Apply them after the user agrees. |
| D1206 | The tuning adds a line for a project topic to `PROJECT_RULES.md` with the approval of the user. A general topic, also a blocklist word, goes to `setup-finding`. It never changes a skill or an agent definition. The skill `review-pattern` writes each change of a review pattern. |
| D1207 | The ruleset files hold no content of the project, such as its entities or its mechanics, outside the tables of `project-init`. `PROJECT_RULES.md` holds it. A tuning line for a project topic goes into that file, into a dependency, or nowhere. |

## Gates
| Gate | Tool | Conditions |
|---|---|---|
| Step | `step_close close` | The milestone tables hold the id of the step. Each required scope has a completed verdict. Each problem has an answer. No `Important` problem is open. The plan changed no setup path. A step of the `Steps` table changed no file under `docs/wiki`. An approval covers the approval paths. The verification, `tools.check` and each test file that the step changed pass. The evidence file exists. A research step added a research file and changed no source or test file. |
| Plan merge | `plan_close merge` | The worktree is clean. The plan branch holds the tip of the milestone branch. Each step is complete. Each problem has an answer. When D1102 requires a review, the newest own commit of the plan is the `Review passed:` commit. Only a sync without a conflict follows it. A plan whose diff touched a boundary has the security verdict that D1113 demands. On the merged tree, `tools.check`, the whole suite and each `COMMAND` check of the `Verification` section pass. They run in new processes of the tools of the merged tree. |
| Plan | `plan_close` | The work tree is clean. No source or test file and no setup path changed after the `Plan merged:` commit. Each step is complete. Each problem has an answer. The tuning ran. Each extension has a decision. An approval covers the approval paths of the close. The memory lint, `tools.progress`, `tools.licenses` and `tools.check` pass. When the `Plan merged:` commit changed a manifest of `[security]`, the dependency audit passes. A plan whose merge touched a boundary has the security verdict that D1113 demands. |
| Milestone | `milestone_close` | A milestone review record exists. No trust boundary changed since the last `security reviewed` record, or since the start of the milestone without one. Each feature is `done` or `dropped`. The `Bugs` table is empty. Each plan is in `archive/`. Each acceptance check of a `done` feature passes. `tools.progress`, `tools.licenses` and the whole suite pass. |

| ID | Rule |
|---|---|
| D1400 | A step of a dropped feature or a dropped bug is not necessary for a gate. |
| D1401 | A premature close accepts open features. The tool sets them to `migrated`. It keeps the security condition of the milestone gate. |
| D1402 | The reviewer result never replaces a user approval. |
| D1403 | A gate failure names the missing item. |
