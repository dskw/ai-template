# Test rules

## Feature tests
| ID | Rule |
|---|---|
| T001 | Each feature has one test. The test checks one outcome that the user can see or measure. |
| T002 | A test checks the result, for example the shape of the output data or the scene after user actions. A test does not read an internal state. |
| T003 | A test does not supply dummy data that skips a part of the changed code. |
| T004 | Write a test of smaller scope for an algorithm, and for a rule of one module that the step adds or changes. A test of smaller scope calls the public functions of its module only. The feature test checks the outcome, and the smaller tests check the properties. |
| T005 | Do not write a test for a setter, a getter or a utility. |
| T006 | A new outcome of a feature extends the test of the feature. Do not add a second feature test. |
| T007 | The name of a test is the name in its check: `TEST <name> passes`. |
| T008 | A test checks a property of the behavior. It never asserts that a value equals its own setting, also not with the setting read from the program or a data file. |
| T009 | A step that replaces a mechanism audits the tests of that mechanism against the new design. A step of the same plan rewrites each check that passes with the new path broken. |
| T010 | Before keeping a check, identify what would break without it. Try a second valid implementation. If the check rejects it, test the shared outcome on representative inputs at the least precision that catches the failure. Group variants of one cause under the same property. Examples include input delivery across frame schedules and membership without duplicates across valid orders. Keep exact checks for exact requirements such as inclusive expiry or specified rounding. A precise reproduction can stay temporary. Keep required regression coverage and the approvals of C013. Never widen a tolerance to pass. |

## Fakes
| ID | Rule |
|---|---|
| T100 | A fake replaces an external system only: a database, a network service, the clock, the filesystem or a device. A fake never replaces a function of the project under test. |
| T101 | Each boundary has one fake. The fake lives in the test support folder. |

## Regression tests
| ID | Rule |
|---|---|
| T200 | Each bug that a test can show has one regression test. The `Acceptance` column of the bug row names it. A bug that no test can show has a manual check as acceptance. |
| T201 | The fix step writes the regression test before the fix. |
| T202 | The regression test fails on the code without the fix and passes on the code with the fix. |
| T203 | A regression test checks the result that the user sees, under the rules T002 to T003. |
| T204 | A regression test stays in the suite after a tool removes the bug row. |
| T205 | A fix of a failing test removes the cause of the failure. A longer wait, a retry, a wider bound or a delay is not a fix. |

## Test runs
| ID | Rule |
|---|---|
| T300 | Run tests with `python -m tools.test <name> [<name> ...]`, in one call for all names. Run a check line of the plan as it stands, for example `python -m tools.test "COMMAND <name> passes"`. Run the suite with `python -m tools.test`. A bare name of a command of `tools/project.toml` runs that command. A name that is neither a command nor a test fails before any build. |
| T301 | Select one unique identifier from `test_list` in the target worktree. Quote names with spaces or punctuation. An exact entry takes precedence. A name can select one unique entry that ends with a space, colon, slash or dot and that name. Without a catalogue, a name matches one whole part of a test name. Only `--contains` requests a substring. The output names each completed test. |
| T302 | The tool runs a failed test three more times alone. `fails each time` names a steady defect, `fails in n of 4 runs` a test without a fixed result. Both fail the gate. A run with more than five failed tests runs none again, because so many failures share a cause. Never run a failed test again by hand to make a gate pass. |
| T303 | Run the test of a step with `--step <step>`. The tool writes the evidence file and makes no commit. The step tool commits the evidence with the review start and with the step close. Each run in the file names its run time. The line `tree: committed` marks a run on a tree without an uncommitted file that ends a pass under T315. The step close accepts the newest passed run of a check with that mark while no such file changed since its commit. This holds for its verification and for each changed test. It prints the run that it accepts and runs each other check. |
| T304 | In a fix step, run the regression test or the acceptance command with `--step` and `--fails` before the fix, then with `--step` after the fix. A test needs an assertion failure of the selected test in a fresh report without runner errors. A runner command needs an assertion failure in that report. Other commands count by exit code. |
| T305 | A step runs its verification and the tests whose files it changes or adds. Nothing else. |
| T306 | A plan close runs the whole suite and the `COMMAND` checks of its `Verification` section in the worktree before the plan review. The plan merge runs them on the merged tree. Both start no run whose recorded pass holds under T315, and print the pass that they accept. The milestone close runs the whole suite too. Each gate skips an on-demand check of `on_demand` in `tools/project.toml` and accepts its recorded pass instead. |
| T315 | In the worktree of a plan, `python -m tools.test` without `--step` records a pass of the whole suite with its commit in `problems.md`. It records a command of the plan verification the same way, and so does the start of the plan review. The plan merge records its passes at the merge commit. A pass holds while each file that changed since that commit is a record that the tools write. These records are `plan.md`, `progress.md`, `problems.md` and the evidence of a plan, the archives, the milestone files, `PROGRESS.md`, the memories and `docs/IDEAS.md`. Each other change ends the pass, also a binding, a test file, a fixture or a document. A run beside such an uncommitted change records no pass, and a failed run ends the pass. The commit of a record never restarts a review round and never ends a deferral. A suite pass with a test report writes the names of its tests to `evidence/suite-passed.txt` of the plan. The plan check, the bug verification and the plan close accept a test from a suite pass that holds. They do so only when that file names the test, and run the test otherwise. |
| T308 | A test takes no fixed resource of the machine, for example a fixed port or a fixed file outside its own folder. It passes while other tests run. |
| T309 | The configuration of the test runner ends a test after the per-test timeout. `python -m tools.test` ends a run after `test_run_limit` seconds and reports the hang. A run of an on-demand check ends after `on_demand_run_limit` seconds when the bindings hold that number. |
| T310 | A failure of the whole suite at the milestone close is a bug. Run `bug-report` for it and fix it in a fix plan before the close. |
| T311 | A call of `python -m tools.test` waits max nine minutes. Then it prints `still running` and the run goes on. Call `python -m tools.test wait` in the foreground until it prints the result. A run for another worktree takes `--worktree <path>` before `wait`. The last lines of each run are the line `summary:` with the run time and the failed tests. |
| T312 | With `--review`, use only catalogue names under T301, test functions, qualified function paths or commands of `review_commands`. For shell punctuation, percent-encode the test name as UTF-8, for example `--review --encoded A%26B` for `A&B`. Discovery needs reviewer permission under D2924. The tool refuses the suite, other commands, folders, patterns and ambiguous names. |
| T313 | A nonzero exit or a runner error fails a run even when all selected tests pass. A missing, skipped or incomplete result cannot pass a selected test. Count only completed tests from the current run. |
| T314 | A test writes to the disk only what its case reads back. Prefer memory to a file. Share a read-only fixture in place of a copy per test. Create no repository, build output, log or temporary file that a cheaper case makes needless. |

## Test selection
```mermaid
flowchart TD
    start[A step changes code] --> bug{Fix step of a bug?}
    bug -->|yes| show{Can a test show the bug?}
    show -->|yes| regression[Write the regression test first]
    show -->|no| manual[Use the manual check of the bug row]
    regression --> failing[Run it with --step on the code without the fix]
    failing --> passing[Fix the code and run it again]
    bug -->|no| exists{Does the feature have a test?}
    exists -->|yes| extend[Extend the test of the feature]
    exists -->|no| feature[Write one test for the feature outcome]
    feature --> algorithm{Does the step add an algorithm or a rule of one module?}
    extend --> algorithm
    algorithm -->|yes| small[A test of smaller scope is allowed]
    algorithm -->|no| done[No more tests]
```

## Project rules
| ID | Rule |
|---|---|
| T400 | The test rules of the project are in `docs/rulesets/PROJECT_RULES.md`. |

## Test runner
| Runner | Support folder |
|---|---|
