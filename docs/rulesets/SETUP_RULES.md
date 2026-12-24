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

## Delegation
| ID | Rule |
|---|---|
| D2520 | Start a fresh session in the intended checkout. Run `python -m tools.progress status` when no hook ran, and follow `resume:` before a new operation. |
| D2521 | Check prior work with Git, the plan, problem rows and evidence. Never infer a review pass from a missing report. Check the original requirements and repeat missing analysis in the open round. |
| D2522 | Previous conversations, agent logs and worker outputs are optional. A provider switch needs no change to the project. |
| D2523 | A benchmark experiment uses a separate runner in the template checkout with approved historical excerpts. Keep each run on one provider. Never use benchmark sessions for project work or pass them any session context. |
| D2524 | Set the visible title at each agent launch, including each worker of a batch. Start with the most specific work id when available, with the plan id before a step id. Give the activity and at least two words that describe the subject. |
| D2525 | For a lead, use (Lead) as the activity. For a plan lead, review or close, include the full plan title. For research, use the full research id and the topic. For a worker, name the subject of its question. When the client limits the title, keep a short topic and show the full title in the task list or launch report. |
| D2526 | When Codex restricts `task_name`, convert the title to a unique name with lowercase letters, digits and underscores, such as `m016_p003_lead_keyboard_shortcuts`. Keep the agent role, the routing options, the request marker and the task text unchanged. |

| Work | Session titles |
|---|---|
| Plan | `M016-P003 (Lead) Keyboard shortcuts`, `M016-P003 Review Keyboard shortcuts`, `M016-P003 Close Keyboard shortcuts` |
| Step | `M016-P003 S03 Implement key bindings`, `M016-P003 S03 Review key bindings`, `M016-P003 S03 Close key bindings` |
| Research | `M016-P003-R01 Research input timing` |
| Milestone | `M016 Review keyboard navigation`, `M016 Close keyboard navigation` |
| Worker | `M016-P003 S03 Check duplicate bindings` |
| Work without an id | `(Lead) Agent session naming` |

| ID | Rule |
|---|---|
| D2527 | Identify the current provider from the session as `claude`, `codex`, `antigravity` or `pi`. Never infer it from installed programs. |
| D2528 | Run `python -m tools.routing capabilities --provider NAME --free-slots N` and check the listed roles, models, hooks and tool permissions in the active client. A file or CLI cannot prove client support. Use `--no-native` when the client lacks native agents. |
| D2529 | Preview a decision with `python -m tools.routing show --provider NAME --agent ROLE --tier TIER`. Treat a printed tier as the minimum and keep it for routine work. Select a higher minimum with the task options of the table below. For a review round, run `python -m tools.routing review <step|plan>` instead. |
| D2530 | Before each full agent launch, run `routing request` in the assigned worktree with the options of `show`, and resolve each `blocked` condition first. The stop hook uses that worktree for the matching provider, role and invocation. The batch tool handles excerpt requests. |
| D2531 | Put the returned `marker` alone on a line of the task. Without a transcript, ask the full agent to repeat it on its own final line. Keep it out of repository records. |
| D2532 | Apply the route through the current provider only. Never send a task to a different provider and never delegate between local and cloud models. When a binding cannot run, report it and keep the current session. |
| D2533 | In Antigravity, finish a full agent with `python -m tools.agent_report finish ID --provider NAME --agent ROLE --status completed`. Use `failed` or `incomplete` where applicable. The batch tool handles workers. |
| D2599 | For a task outside a plan with no open milestone, keep each invocation id through recovery. After collecting the report and consuming the measurements and worker results, run `python -m tools.agent_report retire ID` for each invocation in its assigned worktree. Repeat after interruption. Keep unfinished requests. |

| Situation | Option or action |
|---|---|
| A deterministic check suffices | Run the tool directly. |
| Independent evidence questions | Use `worker-batch` on light. For a lookup use `--task lookup`. |
| Bounded implementation | Use `--task implementation` for a standard minimum. |
| Structural decision | Use `--task architecture` for a deep minimum. |
| Step review, plan review or short check | Run `python -m tools.routing review <step|plan>`, with `--short-check` for the short check. It takes the tier of the round record. Never pass `--tier` or `--task review`. |
| Required security review | For a plan, run `python -m tools.routing review plan --scope security` with a separate full reviewer. For a milestone, run the routing command that `python -m tools.milestone_close security` prints. Both select deep. |
| Failed verification, conflicting evidence or scope growth | Investigate the cause. Repeat `--escalate` with each applicable value from `failed-verification`, `conflicting-evidence` and `expanded-scope`. |
| Missing prerequisite | Use `--escalate missing-evidence`. Obtain the input before a new request. |
| Unresolved result at the highest tier | Narrow the question or ask the user. Keep all mandatory gates. |

| ID | Rule |
|---|---|
| D2534 | Use `--profile NAME` per command or `SETUP_PROFILE` for this session only. `SETUP_PROVIDER` is a process-local default. Keep both out of shared configuration. Execution profiles control dispatch, model profiles control model bindings. |
| D2535 | Share the available client slots across concurrent batches. Respect user limits. Run Pi and economy workers in sequence. A null routing limit means the client slot count is unknown. Reduce concurrency for rate limits, shared builds or a busy host. An excerpt worker never starts an agent. A full agent starts agents only within the depth of the provider. |
| D2536 | Select the model per client as the table below states. Never equate the Antigravity classes `inherit`, `flash` and `pro` with a current model. Use the native planner of Antigravity and never repeat its planning in another agent. |
| D2550 | Promote a review above its derived tier only with `--promote TIER --reason "TEXT"` of `routing review`. The reason has 3 to 30 words. Add the recorded `promoted_from` and `reason` to the run log row. |

| ID | Rule |
|---|---|
| D2551 | Start leads only through `team-run` when the user invokes `/team-run` or clearly asks for team coordination. A provider supports lead teams when `routing capabilities` prints `teams` as true. The depth of the provider is then 2 or more and `teams` of `tools/project.toml` is on. Confirm in the client that an agent can start agents. |
| D2552 | During `team-run`, the main session orchestrates from the main repository. It writes no source and no test file and leaves implementation, fixes and verification to the leads. With `teams` on, the write hook also protects source and test files outside `team-run` where the hook input names agents. An unfinished merge in the main repository lifts the refusal. |
| D2553 | The orchestrator starts one `lead` per requested plan worktree or requested goal outside a plan. It asks the user, runs each command with an answer and runs each merge, one at a time. |
| D2554 | A lead takes the part of the main session in its worktree. It writes within its scope, starts its own agents and keeps the integration. Where a rule names the `implementor`, the lead can do that work itself. A fresh `reviewer` then does each check that a rule gives the main session. One agent writes in a worktree at a time. A lead never starts a lead. |
| D2555 | Give each lead its number of agents. The leads, their agents and the excerpt workers together stay within the limit of D2535. |
| D2556 | During `team-run`, work that no plan binds runs in the worktree of `python -m tools.team open NAME`. `close NAME` merges it after the check and the suite pass on the merged tree. `drop NAME` deletes it. No step gate and no plan review applies to it. The status of the main repository lists each open team work. Finish the close of a plan before a team close. Close or drop each team work before the milestone closes. |
| D2557 | By default, one session per worktree runs the work as the status prints it. |

| Client | Model selection |
|---|---|
| Claude Code | Use native subagents. Bind light work to Haiku when available. Check the actual model against any session overrides. |
| Codex | Start each agent in a fresh context with explicit model and effort of its tier from `tools/project.toml` when bound. Leave both unset for inheritance. |
| Antigravity | Select the session planner and executor in the client. Where available, use Neon or Carbon for planning and Hydrogen for execution. Keep custom agent classes separate. |
| Pi | Verify the local profile, the project extension and the runtime extensions. Run one local agent at a time. |

| ID | Rule |
|---|---|
| D2537 | Start Pi with the portable launcher at the root of a trusted checkout. It sets `SETUP_PROVIDER=pi` and `SETUP_PROFILE=local`. Keep Pi out of `[models]` of `tools/project.toml`. |
| D2538 | Run `python -m tools.local_status strata --provider pi` before local work and wait for the context of `[local]` and an idle server. Keep GPU generation jobs idle during the session. |
| D2539 | Check that Pi loads `.pi/extensions/setup-hooks.ts` and has the runtime extensions `agent`, `AskUserQuestion` and `web`. When one fails to load, stop before any project change. Restart Pi after an update. |
| D2540 | When the local check fails, stop local tasks. Never start, stop or switch services and never fall back to another provider. For a difficult task, narrow the scope, inspect more evidence or repeat an independent check with the same model. |
| D2541 | In a project with a local GPU broker, run `python -m tools.local_status broker` before a generation job. When the local model owns the GPU or the queue cannot accept work, report the blocked step. A local session never swaps out its own model. |
| D2542 | Use `worker-batch` for mixed jobs and dispatch only the current wave. Send only selected evidence to excerpt workers. Without a role identity from a hook, use native permissions and the no-tools role instructions. When the client cannot enforce the boundary, process excerpts sequentially in the session. |
| D2543 | The lifecycle status in `agent-runs.jsonl` cannot establish correctness. A missing or invalid worker reply can still receive a corrected merge. |
| D2544 | An unavailable measurement is unknown. A binding records intent and only the provider supplies an observation. When comparing models, include the cost per accepted result and keep API list prices apart from subscription charges. Never use logs or benchmarks as a requirement to continue work. |
| D2545 | Provider verification: run the native provider under the signed-in OS user, because a sandbox account can load separate configuration and trust state. For Codex, inspect `/status` for the project folder, model, effort and permissions, and `/hooks` for the generated source. Trust each expected definition after review and repeat the discovery from a project subdirectory. |
| D2546 | Verify startup output, command refusal and saved agent reports. Confirm the requested model and effort in the resulting agent and the session title of D2524 in the session list, task list or launch report. |
| D2547 | For each approved MCP server, run `python -m tools.provider` and report each server that the generation leaves out for a provider. Check its registration in the active client. Leave trust prompts to the user and report missing credentials or pending trust without sending data. |
| D2548 | Discover the expected MCP tool in that session and call it on a small isolated fixture for its `used_for` task. Confirm the expected result and worktree. |
| D2549 | Report an MCP server as verified only after that call succeeds. A generated entry means configured only. Report a failed task even when the server starts. |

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
| D2608 | No size limit applies to an instruction file. The template monitors its growth. `python -m tools.check sizes` prints bytes per ruleset file, skill and agent definition, and totals per group. Use `--since <commit>` for changes and `--ref <commit>` for a revision. Only the template adds `Template growth` to each commit. It compares the staged tree with its parent and lists rule changes by id, source counts and size changes. |
| D2609 | Each commit message in the template holds the line `Applied by: <provider>, <model>, effort <effort>` or `Applied by: human`. The `commit-msg` hook refuses a commit without it. A merge needs none. An optional line `Reviewed by:` has the same form. A finding draft holds `reported_by` with provider, model and effort, and the issue shows it in `### Reported by`. Use `unknown` for an effort that the session does not show. Release notes and the closing comment of an issue repeat these values. |

## Tools
| ID | Rule |
|---|---|
| D2510 | Each tool runs as `python -m tools.<name>`, a tool of the project as `python -m <project_tools>.<name>`. Each tool prints its usage on a call with wrong arguments. The usage names the selftest of a tool. |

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
| `selftests` | Runs the selftests in suites side by side, each suite in one process. A selftest calls a tool in its own process, and a fixture project takes the tools from the checkout. Only a case of a process boundary starts a process. `--changed [BASE]` runs only the selftests whose recorded tool use the changes reach. In the template, a run refreshes that record of its selftests in `tools/selftests.toml`. It ends with the request to commit a changed record. The record needs Python 3.12 or later. The release check runs each of them once and fails on a changed record. |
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
| `check_names` | Checks each name against the word choice of C010, and lists and prunes the open renames of `docs/RENAMES.md`. |
| `rule_ids` | Checks the rule ids and the range sentences, as D009 names it. |
| `docs_lint` | Runs Vale and the content check, and checks a text against its word limit. |
| `build_wiki_bundle` | Writes and checks the offline wiki bundle. |
| `wiki_check` | Checks the wiki pages against the page plan and the page types. |
| `wiki_write` | Opens and closes the wiki window, refuses a read of the wiki outside it and switches the wiki off. |
| `check_package` | Builds and starts the manual check package of a plan or of the milestone close. |
| `security` | Prints the security scope of a plan and runs the dependency audit. |

The formats of the provider source, the provider generation and the bootstrap are in `tools/PROVIDER.md`. Rules D2700 to D2702 and D2800 to D2802 are in `tools/PROVIDER.md`.
The project init and update and the bindings of `tools/project.toml` are in `.agents/skills/project-init/BINDINGS.md`. Rules D2900 to D2966 are in `.agents/skills/project-init/BINDINGS.md`.
