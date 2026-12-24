# Project init and update
The flow of `project-init` and `project-update` and the bindings of `tools/project.toml`.

## Flow
```mermaid
flowchart TD
    setup[python -m tools.setup] --> design{Design documents?}
    design -->|yes| derive[Derive the answers]
    design -->|no| ask[Ask the user for the source]
    ask -->|describe now| questions[Ask the questions]
    ask -->|add documents first| stop[Stop]
    derive --> questions
    questions --> capabilities[Compare project tasks and tools]
    capabilities --> summary[Show all writes and installations]
    summary --> confirm{User confirms?}
    confirm -->|change| questions
    confirm -->|yes| write[Write the bindings]
    write --> tool[python -m tools.project init]
    tool --> readme{Root README missing or unchanged from release?}
    readme -->|yes| create[Write the project README]
    readme -->|no| commit[Commit: Project initialized]
    create --> commit
```

| ID | Rule |
|---|---|
| D2900 | The project has its bindings when `python -m tools.project check` passes. |
| D2901 | `project-init` never decides an answer. A question without answer stops it. |
| D2902 | The user confirmation of the summary is the approval for the protected paths that the skill writes. |
| D2903 | `project-update` runs only when no plan is active. It writes the changed bindings only. |

The example binds a Python project.

```toml
product_terms = ["Route Planner", "waypoint"]
start_version = "0.0.0"
main_branch = "main"
ci = "none"
test_suite = "pytest"
test_command = "pytest -n auto {names}"
test_report = "build/junit.xml"
test_run_limit = 1800
test_support = "tests/support"
defer_text_reviews = []
code_folders = ["src", "tests", "tools"]
dependency_source = ".venv/Lib/site-packages"

[[language]]
name = "python"
extensions = [".py"]
source = ["src"]
tests = ["tests"]
format = "ruff format --check {files}"
lint = "ruff check {files}"
comments = "python scripts/comment_check.py {files}"

[commands]
build = "python -m build"
lint = "python -m tools.check --lint-only"

[environment.formatter]
version = "1.2.3"
probe = ["formatter", "--version-number"]
verify = ["python", "{root}/scripts/check_format.py", "{tool}"]
install = ["python", "{root}/scripts/install_formatter.py", "{version}"]

[models.claude]
light = "haiku"
standard = "sonnet"
deep = "opus"

[models.codex]
light = { model = "gpt-6-luna", effort = "high" }
standard = { model = "gpt-6.2-sol", effort = "medium" }
deep = { model = "gpt-6.3-astra", effort = "medium" }

[security]
audit = "pip-audit"
manifests = ["requirements.txt", "pyproject.toml"]
include = []

[[security.boundary]]
name = "web requests"
paths = ["src/api/**"]
patterns = ['request[.](args|form|json)']
instructions = "Any client on the network sends these requests. Each field is untrusted."

[start_script]
windows = "bat"
linux = "sh"

[licenses]
commercial = true
paid = false
held = ["Example Font Pro"]
free = ["MIT", "Apache-2.0"]
dependencies = "python scripts/dependency_licenses.py"
```

| ID | Rule |
|---|---|
| D2904 | `ci` is `none` or the path of the pipeline file. The pipeline runs `python -m tools.check` and `python -m tools.test`. |
| D2905 | Bind `test_command` to the exact selection mode of the runner. Run only `{name}` or all requested `{names}` in parallel. Fail on unknown names. For catalogue entries, use a direct command with `{name}` or a separate `{names}` argument. The tool splits this command before substitution and passes each identifier as one literal argument without a shell. |
| D2906 | Optional `test_report` names a JUnit XML file. Each runner call must write a fresh, complete file when set. Use `failure` for assertions, `error` for runner problems and `skipped` for tests that did not run. Without a report, the exit code decides the result. A test with `--fails` needs a report. |
| D2907 | A bound folder exists: each source folder, each test folder and the test support folder. A project without a file of its languages is exempt. |
| D2908 | `[commands]` holds each command of a `COMMAND <name> passes` check. A project with a second test runner binds it as an entry of `[commands]`. |
| D2909 | `format` and `lint` are check commands. They do not change a file. |
| D2910 | `{files}` is optional. The tool replaces it with one changed file, or with the source and test folders. |
| D2911 | Each command is a command line of the stack of the project, for example `cargo test {name}` or `cargo clippy`. |
| D2912 | `dependency_source` is optional. It names the folder with the source of the installed dependencies. `python -m tools.project source` prints its absolute path in the main repository, also in a worktree. |
| D2938 | `code_folders` is optional. It lists the folders of source code and tools. A step review starts on `deep` only when its diff changes such a folder. Without the key, the source and test folders of each language and `tools` count. |
| D2943 | `defer_text_reviews` is optional. An absent or empty list keeps full step reviews. Only the user selects exact paths under Risk in `docs/rulesets/REVIEW_RULES.md` for D1001. |
| D2953 | `review_mode` is optional. It is `step`, the default, or `plan`. With `plan`, `step_close review` defers the review of each step to the plan review, with the record of D1001. A research step and a step with a mutation run keep their step review. An approval path or a setup path keeps it too, and `--full` forces one. |
| D2966 | `design_write` is optional. It is `approval`, the default, or `agent`. With `approval`, the pre-write hook refuses a write of the agent to `docs/design/` under D1519. `design_folders` is optional. It lists the subfolders of `docs/design/` that the agent can always write, for example a folder of sketches. `project-update` changes both. |
| D2955 | `teams` is optional. It is `on`, the default, or `off`. With `off`, the main session starts no lead and keeps its writes. |
| D2954 | `max_review_rounds` is optional. It is a count of at least 1, default 3. It caps the review rounds of a step and of the plan review under D1003 and D1109. |
| D2944 | Each optional `[environment.NAME]` binds one approved tool or component. Use lower case letters, digits and underscores. Start with a letter. Bind portable argument lists for `probe`, `verify` and optional `install`. Bind the exact `version` only when restore must refuse each other version. Use the command contract in `tools/SETUP.md`. Keep local paths and secret values out of Git. |
| D2913 | `comments` is optional. It is a check command that refuses each comment without a tool reason. `python -m tools.check` runs it with `format` and `lint`. |
| D2914 | `test_run_limit` is the time limit of one test run in seconds. The per-test timeout lives in the configuration of the test runner. `on_demand_run_limit` is optional. It is the time limit in seconds of one run of a check of `on_demand`, for example `on_demand_run_limit = 14400`. Without it `test_run_limit` holds for such a run too. |
| D2915 | `test_binaries` is optional. It lists the globs of the test executables. Before a run, `python -m tools.test` ends each process of such an executable that still runs. A run holds a lock of its worktree. A second run beside a live run stops with a message and ends no process. |
| D2936 | `busy_programs` is optional. Each table names a `program` stem and a `label`, for example `build`. Optional `flags` limit it to calls with one of them. An optional `root_variable` names the environment variable that holds the root of its worktree. A timing check refuses while such a process runs. |
| D2941 | `review_commands` is optional. It lists the names of `[commands]` that run without a build and in a few seconds, for example the selftests of the setup tools. A reviewer runs them with `python -m tools.test --review`. |
| D2939 | `build_tools` is optional. It lists the names of the setup tools of the project that build, for example a wrapper of the build program. Each name has its file in `tools/` or in the folder of `project_tools`. The background hook of `agent_report` refuses a call of such a tool in the background, like a call of the test tool. |
| D2940 | `project_tools` is optional. It names one folder outside `tools/` for the tools of the project, a Python package that runs with `python -m <folder>.<tool>`. The folder counts as code and is no protected path, so a plan changes it. |
| D2916 | A manual check requires `[start_script]` for the platform that runs the check. It maps each platform to the file type of a start script of a manual check package, for example `windows = "bat"`. A start script passes its arguments to the program. |
| D2917 | `toolchain_folders` is optional. It lists the folders of the tool chain outside the repository that a command of an agent names. |
| D2919 | `[licenses]` holds the license answers of the user. `commercial` says whether the product is commercial. `paid` says whether paid libraries and assets are allowed. `held` lists what the project already holds a license for. |
| D2920 | `free` lists license expressions the project allows by default. Check conditions and credits separately. |
| D2921 | The optional `dependencies` command prints a name, license expression and optional version per line with tabs between fields. Prefer exact versions. The optional `assets` list names globs for outside inputs. |
| D2923 | `[repositories]` is optional. It maps a name to the absolute path of a further repository, for example a template copy of the setup. A problem answer `fixed <name>:<commit>` names a commit of that repository. |
| D2924 | Optional `test_list` prints one unique identifier per line, exactly as `test_command` takes it. Match the JUnit `classname` and `name` with one space between them, or `name` alone without a class. Include the test file stem or a unique function name for T305. Discovery runs without a build or a required report. For review, use a fast command the guard permits or bind the same command line under a name in `review_commands`. Otherwise review uses test functions. Suite runs, the first plan review and the merge compare completed tests with the catalogue and log missing names. |
| D2925 | The runner of `test_suite` and `test_command` runs every test also after a failure, for example without fail fast in its configuration. A full suite check therefore lists each failing test with its message and its log. |
| D2952 | `wiki` is optional and holds `on` or `off`. Without it the wiki is on. D2446 states the effect of `off`. In an initialized project, only `python -m tools.wiki_write off` binds `off`, under D2453. Only Full rewrite of `wiki-write` switches an existing wiki on. |
| D2926 | `wiki_names` is optional. It lists the names in backticks that the wiki names on purpose without code, for example an outside library type or an environment variable. The wiki check of D2414 accepts them. |
| D2927 | `manual_check_folders` is optional. It lists the folders that the manual checks look at under `docs/`, for example the asset sources. A change of a file there makes an earlier manual pass stale, as D308 names it. |
| D2928 | `feature_tests` is optional. It maps the name of a test that builds only with a build feature of the project to its own command line. `python -m tools.test` runs such a test with that command, also alone after a failure, and a suite run adds each of these commands. The `lint` of the language runs a second time with the build feature, so it covers the target of the feature. |
| D2929 | A `MANUAL` check requires `[check_package]` for `python -m tools.check_package`. A milestone warns about missing bindings when you add a manual check. Bind the package with `project-update` before the plan starts. `build` names the build command of `[commands]`. `files` maps a path in the package to a built file or folder. `programs` maps a part to its program in the package. `modes` maps a further mode to a part and its arguments, for example `gym = "client --gym"`. `settings` maps a settings file to its text, where `{agent_port}` stands for the agent port. `agent_port` is the port of a milestone package; a plan package adds the number of its plan. `test_arguments` holds the arguments of the test start of a part, for example `--agent`. `settle_seconds` is the time that a test start must run. |
| D2930 | The optional table `[models]` maps each cloud provider (`claude`, `codex` or `antigravity`) to a table of tiers under D2503. Each tier binds a model name or a table with `model` and an `effort` of `low`, `medium`, `high`, `xhigh` or `max`. The table of a provider can hold the key `profile` alone. Its tiers then come from `[profiles.<name>.<provider>]`. A profile table can hold one table per agent name, which binds single tiers for that agent. `python -m tools.provider profile <provider> <name>` sets the profile in use. For `antigravity` the model is a class of `flash`, `pro` or `inherit`. `python -m tools.provider` writes models into provider files outside Codex, and efforts for Claude Code. Codex takes both from explicit values at each fresh-context agent start. A cloud provider without a table runs each tier on the model of the session. Pi is the only local provider and uses the `[local]` binding of D2950. Leave Pi out of the model tables. |
| D2942 | Bind the effort to the demand: the tier `standard` binds `medium` and the tier `deep` binds `high`. Only the table of the `reviewer` binds an effort above `high`, for its tier `deep`. |
| D2950 | `[local]` is optional. It binds the local model session of Pi. `endpoint` is a loopback HTTP address with a port and no path. `model` has the form `provider/id`. `context` is the context size in tokens. |
| D2951 | A key that `[local]` omits keeps the default of the template. A project without `[local]` runs unchanged. `python -m tools.provider` writes the values into the Pi extension. |
| D2931 | `[security]` is optional. Each `[[security.boundary]]` names a trust boundary with `name`, `instructions`, the globs `paths` and the regular expressions `patterns` for a changed line of a source file. `instructions` are the scan instructions of the security review. `manifests` lists the globs of the dependency list, with the lock file. `audit` is the dependency audit command, for example an advisory scan of the lock file. `audit_max_age_days` sets the local audit interval in days, seven by default. A boundary matches either paths or patterns by default. Use `match = "all"` to require both in one file. `critical = true` marks a boundary that a plan with `security: skip` never crosses without a review. `include` names the excluded categories that the security review checks: `denial of service`, `rate limits` or `resource exhaustion`. |
| D2960 | In `[security]`, write paths with forward slashes and patterns as Python regular expressions. Patterns cover added and removed lines of the languages of the binding. Use a path alone for a handler that needs review on each change. Use `match = "all"` only when the patterns identify each relevant change in those files. Check a boundary on a known change inside its path and one outside it. |
| D2961 | A changed path that matches a `manifests` glob triggers the security review, independent of the boundaries. It also overrides `security: skip` of a plan under D1113, like a boundary with `critical = true`. |
| D2962 | Bind a trusted `audit` command that checks the dependency versions against local advisories. It exits nonzero for findings, missing data or outdated advisory data, and checks the age of its advisory data itself. It names the lock files and manifests that it reads. Keep credentials and private output out of the binding. |
| D2963 | The plan gate runs `audit` when the merge changes a manifest, and at each plan close when you set `audit_max_age_days`. The milestone gate always runs it, also at a premature close. The merge runs it again after a conflict resolution. |
| D2932 | `on_demand` is optional. It lists the names of the checks that depend on host load, for example a measurement of the frame time. Such a check runs only when a caller names it to `python -m tools.test`, alone. The tool refuses it beside a test process of any worktree and beside each process of `busy_programs` of D2936, in a worktree or outside them. The suite, the step close, the plan review and the plan merge skip it and print one line per skipped check. A run with `--step` records its result in the problems file of the plan. The step close, the plan close and the milestone gate accept a recorded pass while no product file changed since its commit. `plan_close check` and `milestone_close check` run such an acceptance without a current pass and record its result. The review pass and the plan merge refuse an on-demand line of the plan verification without a current pass. `plan_close check` in the worktree runs each such line without a current pass and records its result. |
| D2965 | `[on_demand_inputs]` is optional. It maps a name of `on_demand` to the globs of the input files of that check, for example `perf_scene = ["assets/scenes/**", "src/render/**"]`. Then only a change of a file that matches one of these globs makes its recorded pass stale, also a file under `docs/`. A check without an entry keeps the product files of D2932. |
| D2933 | `[build_cache]` is optional. It maps each environment variable of one shared build cache for all worktrees to its value, for example a compiler cache. `python -m tools.test` and `python -m tools.check` set them for each build, test and lint command. A variable that ends in `_WRAPPER` and names a program outside the path is left out with a notice. |
| D2934 | `graphics_tests` is optional. It lists the globs of the test and command names that use the graphics card, and a glob with a leading `!` leaves names out. The suite uses the card when the list is not empty. `graphics_slots` is the number of such runs at the same time over all worktrees, 2 by default. A further run waits for a free slot and prints the wait. `python -m tools.progress status` prints the held slots in the main repository. |
| D2935 | `[audit]` is optional. `source` lists the source folders of the audit, by default the `source` folders of each language. `exclude` lists the folders or globs that the audit leaves out. `patterns` lists the audit patterns of the project. The reviewer of an audit checks them beside the failure patterns. The audit lists each file with an extension of a language. |
| D2964 | `system_temp_files` is optional. It lists the globs of the scripts and tests that must use the temporary folder of the system. Examples are a test of an installer and a script that runs in a container. The check of D1512 skips them. That check reads the folders of `tests` of each language, the folder of `project_tools` and each shell script outside the folders of `source`. |
| D2937 | `confirm_step_close` is optional. It is `prompt`, the default, or `agent`. With `prompt`, a step close with `--answer` runs alone, so the permission prompt shows the user key. With `agent`, the session runs `python -m tools.step_close close <step> --confirmed` after the user answered yes in the chat. No permission rule asks for that flag, and the tool refuses it with `prompt`. The bash guard refuses the flag in a call of a subagent, with both values. The answer of the user in the chat stays necessary for a manual check. Each other command with `--answer` keeps its prompt and runs alone: approvals, drops, step texts and unblocks. |

## Writes
Prepare these writes. Do not write a file before the confirmation.
1. `docs/design/PROJECT.md` with the answers as given, when the user described the project in the session.
2. The `Project` section of `AGENTS.md`: one to three sentences on the product and a link to `docs/design/`.
3. The `Languages` table of `docs/rulesets/CODE_RULES.md`: one row per language, with the naming rules.
4. The `Test runner` table of `docs/rulesets/TEST_RULES.md`.
5. `tools/project.toml` of the example in this file, with the commands of the chosen tools and `comments` per language with a comment check. Put the product name first in `product_terms`. Add `design_write` and `design_folders` with the answer of question 20, `test_run_limit` and `[start_script]`, and `dependency_source` when the user named a folder. Add `[licenses]` with the answers of questions 13 to 16, and its command `dependencies` when the stack has a manifest. Add `test_binaries` when the test runner builds its own test executables. For planned manual checks, include `[check_package]` under D2929. Add `manual_check_folders` when a manual check looks at files under `docs/`, for example asset sources. Add `[models]` with the answers of question 17, one table per cloud provider whose models the user named. Add `[security]` with one boundary per answer of question 18, the manifests of the stack and its dependency audit command. Set `confirm_step_close` to the answer of question 19.
6. The per-test timeout in the configuration of the test runner.
7. Use `0.0.0` unless the user answered that the product is in deployment, then use the version that the user names.
8. Set `main_branch` to the output of `git branch --show-current`.
9. The pipeline file that runs `python -m tools.check` and `python -m tools.test`, only when the user named a pipeline.
10. The rows of the Non-ASCII allowlist in `docs/rulesets/CODE_RULES.md` that the stack needs, for example localization files.
11. The environment bindings and MCP choices from `.agents/cases/project-environment.md`.
12. The settings of the section Wiki and the page plan of question 12, under Page plan in the `wiki-write` skill.
13. `docs/LICENSES.md` with the table of the section Licenses file and no row.
14. The starter pages with verified content under `docs/rulesets/WIKI_RULES.md`. Remove unused starter prompts.
    Keep local wiki checks and exports as entries of `[commands]`.
15. `docs/rulesets/PROJECT_RULES.md` with the sections Code rules, Test rules, Work rules, Foreign names and Review patterns, each with an empty table, and the section Wiki.
16. `docs/ARCHITECTURE.md` in the form of `docs/rulesets/ARCHITECTURE_RULES.md`, with an empty Layers table, an empty Dependencies table and no record line.

## Root README
`python -m tools.project init` creates a missing root `README.md` or replaces the release copy when it matches `readme_sha256` in `tools/setup.lock`.
It keeps all other copies. The new README uses the first product term as its title and the Project section of `AGENTS.md` as its summary.
It links to the design and developer wiki and lists the setup, check and test commands.
`project-update` leaves this file alone.
