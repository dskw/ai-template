# Setup rules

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
| D2605 | A fact about the project lives in `docs/design/`, `tools/project.toml`, a memory or a ruleset file. The skill names that place. A skill names no mode, tool or argument of the project. |
| D2606 | An agent prompt states the role, the input, the procedure and the output. It does not prescribe a decision that the agent can make. |
| D2607 | `AGENTS.md` holds the sections Project, Conventions, Status, Skills, Agents, Memory and Language. A rule longer than one line moves to a ruleset file. |
| D2608 | Each instruction file has a byte budget in `tools/budgets.toml`. `python -m tools.check` fails above it. In the template it also fails for an instruction file that the list does not name. `python -m tools.check sizes` prints bytes per ruleset file, skill and agent definition, and totals per group. Use `--since <commit>` for changes and `--ref <commit>` for a revision. Only the template adds `Template growth` to each commit. It compares the staged tree with its parent and lists rule changes by id, source counts and size changes. |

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
