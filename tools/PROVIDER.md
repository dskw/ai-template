# Provider source and generation
The source of the agent setup, its generation into the provider files and the bootstrap of a machine.
The rule D2503 of `docs/rulesets/SETUP_RULES.md` names the tiers.

## Source schema
| File | Fields |
|---|---|
| `.agents/skills/[NAME]/SKILL.md` | Frontmatter: `name` equal to the folder name, `description`, optional `tier`. |
| `.agents/source/agents/[NAME].md` | Frontmatter: `name` equal to the file name, `description`, `tier`, `tools`, optional `bash_allow`, optional `edit_allow`. The body is the prompt. |
| `.agents/hooks.yaml` | List of entries: `event`, `matcher`, `command`, `timeout` in seconds. |
| `.agents/mcp.yaml` | List of entries: `name`, `command` or `url`, optional `args`, optional `env`, `used_for`. |

| ID | Rule |
|---|---|
| D2700 | `tier` is `light`, `standard` or `deep`, as D2503 names it. A skill without `tier` runs on the model of the session. `tools` is a subset of `read edit write bash grep glob web agent`. The tool `agent` lets the agent start sub agents. `bash_allow` is a list of command prefixes. When the last word of an item holds `*`, each further word of the command matches that glob, and at least one follows. `edit_allow` is a list of globs. |
| D2701 | `event` is `session_start`, `pre_tool_use`, `post_tool_use` or `subagent_stop`. Claude Code and Codex have `subagent_stop`; its matcher takes those provider keys and matches the agent name. A command has the form `python -m tools.<name>`. `matcher` is one string, or one string per provider with the keys `claude`, `codex`, `pi` and `antigravity`. A provider without a key gets no such hook. |
| D2702 | `env` holds names of environment variables, never a value. A `url` entry has max one name, the bearer token. `used_for` has max 12 words. |

```yaml
- name: docs-lookup
  command: npx
  args: ["-y", "docs-lookup-server"]
  env: [DOCS_API_KEY]
  used_for: Framework documentation lookup in implementation steps
```

## Provider generation
`.agents/` and `AGENTS.md` are the source. `python -m tools.provider` generates the files of Claude Code, Codex, Pi and Antigravity. Commit the generated files.
Antigravity reads `.agents/` itself, so its generated files lie there. It scans one level deep and never reads `.agents/source/`.

| | Claude Code | Codex | Pi | Antigravity |
|---|---|---|---|---|
| Instructions | `CLAUDE.md` with `@AGENTS.md` | `AGENTS.md` | `AGENTS.md` | `AGENTS.md` |
| Skills | copy in `.claude/skills/` | `.agents/skills/` | `.agents/skills/` | `.agents/skills/` |
| Agents | `.claude/agents/*.md` | `.codex/agents/*.toml` | Runtime `agent` tool reads `.agents/source/agents` | `.agents/agents/*.md` |
| Hooks | `.claude/settings.json` | `.codex/hooks.json` | `.pi/extensions/setup-hooks.ts` | `.agents/hooks.json`, each command behind `antigravity_hook` |
| MCP servers | `.mcp.json` | `.codex/config.toml` | `.pi/mcp.json` | `.agents/mcp_config.json` |
| Model of a tier | `model` of the agent and of the skill copy, and the model next to each tier of an agent start in the skill copy. `inherit` without a binding. `effort` of the agent when bound, and next to the model in the skill copy. A tier in a skill line takes the binding of the agent that the line names before it | Explicit model and effort at each fresh-context start. Agent files leave both unset. The printed effort uses its binding, else `low`, `medium`, `high` by tier | One local Strata model for the whole session | model class `flash` or `pro` when bound, else `inherit` |
| Tool limits of an agent | `tools` list, project hook `agent_guard` with `agent_type` | Command and write guards with `agent_type`; other limits in the prompt | Command and write guards in the project extension | `tools` list, the rest stated in the prompt |

| ID | Rule |
|---|---|
| D2800 | Run `python -m tools.provider` after a change to `.agents/`, `AGENTS.md` or `[models]` outside an agent session. `python -m tools.provider check` fails when the source or `[models]` changed after the last generation. |
| D2801 | Use `.agents/cases/project-environment.md` for the first MCP choices. Change them through `project-update` only. |
| D2802 | A provider change takes effect in the next session. |

Provider facts include Codex checks with CLI 0.177.3 on Windows in December 2026. Pi checks used the portable Windows client 1.10.0.
A row names a version only as the minimum of its fact. `python -m tools.setup` prints the installed version of each provider and warns below a minimum of its list `MINIMUMS`.
The Antigravity facts come from its documentation of December 2026. No session ran in Antigravity.

| Subject | Result |
|---|---|
| Claude Code: agent hook in the frontmatter | Not reliable. It fired in a headless session of 2.1.201. It did not fire in the VS Code extension of 2.1.322. The guard runs as a project hook. |
| Claude Code: hook input in a subagent | `agent_type` and `agent_id` since 2.1.290. A project hook runs inside each subagent. |
| Claude Code: hook of a subagent stop | `SubagentStop` with `agent_type`, `agent_transcript_path` and `stop_hook_active`. Exit code 2 keeps the subagent working with the error text. Read in the documentation, not run. |
| Claude Code: effort of an agent | The field `effort` of the agent definition, with `low`, `medium`, `high`, `xhigh` or `max`. An effort of the agent start overrides it since 2.1.292. The variable `CLAUDE_CODE_EFFORT_LEVEL` overrides both. Read in the documentation of December 2026. |
| Claude Code and Codex run log | The stop hook records available transcript measurements in `agent-runs.jsonl` of the milestone logs. It matches requests by invocation id. |
| Claude Code: environment variable in `.mcp.json` | `${NAME}` in `command`, `args`, `env`, `url` and `headers`. |
| Claude Code: provider memory | `autoMemoryEnabled: false` in `.claude/settings.json`. |
| Claude Code: question tool | `AskUserQuestion`, one to four questions, two to four options, multiple select. |
| Claude Code: ask rule | `permissions.ask` in `.claude/settings.json` with `Bash(* --answer *)`, one rule for the variable of a tool commit and three rules for an import of the tools. It asks in each permission mode and for a command inside a compound command. |
| Claude Code: prompt for `cd` with `git` | Not verified. A built-in check is the likely cause: it asks in each permission mode for one command line with `cd` and `git`. An agent in a worktree runs `git -C <worktree>`. |
| Setup findings | Claude Code allows `python -m tools.setup_finding report` in project settings. Codex uses the same prefix in `.codex/rules/setup-finding.rules` for trusted projects. The wrapper limits requests to template releases, issues and comments on github.com. No general GitHub permission applies. Host restrictions still apply. |
| Codex: ask rule | Not generated. The rule D1503 is the only protection there. |
| Codex: agent sandbox | An agent file cannot set `sandbox_mode`. An agent inherits the sandbox of the session. |
| Codex: hooks | `[features] hooks`, on by default. The trust of the project and `/hooks` are necessary. |
| Codex: command hook | The canonical tool name is `Bash`, also for unified exec. The hook passes its command through `tool_input.command`. |
| Codex: hook working directory | Generated commands resolve the Git worktree root before they load a setup module. Direct generated commands pass from the root and a subdirectory. |
| Codex: hook of a subagent stop | `SubagentStop` carries the agent type, transcript path, continuation state and final message. The report guard saves that message and checks active runs. |
| Codex: hooks on Windows | Native checks found all 10 hooks trusted at the root and a subdirectory. Startup, reviewer command refusal and saved reports pass. Agent selection used `gpt-6.2-sol` with `medium` effort. |
| Codex: model of an agent | A model or effort in the agent file overrides the spawn value. Generated files leave both unset for tier selection at each start. |
| Codex: report transcript | The report reader accepts assistant output messages and completed-task messages. Worktree selection uses the write binding, else transcript paths and hook `cwd`. |
| Codex: concurrent timing hooks | Timing uses SQLite transactions for pending calls and log appends. A check with 32 concurrent calls preserves each record. |
| Codex: read hook | Not generated. Codex reads a file through the shell, so no hook sees a whole read. The reviewer of an audit runs `python -m tools.audit record <file>`. |
| Codex: provider memory | `[features] memories`, off by default. |
| Codex: question tool | Use the question tool available in the session. Some sessions expose `request_user_input_async`. Ask in text when none exists. |
| Codex: skill tier | The session looks up the tier of the source skill in `[models]`. |
| Pi: approval | The project extension asks before guarded commands and refuses them when it cannot get confirmation. |
| Pi: runtime extensions | The session needs the runtime extensions `agent`, `AskUserQuestion` and `web` beside the generated files. The generated files alone supply no question, web or sub agent tool. |
| Pi: sub agent stop | The generated extension runs `python -m tools.agent_report stop --provider pi` on `agent_before_settle` for a child session that the runtime `agent` tool starts with `SETUP_AGENT_TYPE` and `SETUP_AGENT_ID`. |
| Pi: settings | The generated `.pi/settings.json` enables grep, find, the runtime tools and image input. |
| Pi: MCP | The generated `.pi/mcp.json` holds the servers of `.agents/mcp.yaml` with `${NAME}` environment variables. |
| Pi: model guard | The generated extension pins the local Strata model only while `SETUP_PROFILE` is `local`. A project on another Pi model skips the guard. |
| Antigravity: discovery | It reads `AGENTS.md` and `.agents/` of the workspace: `skills/<name>/SKILL.md`, `agents/<name>.md`, `hooks.json` and `mcp_config.json`. It scans each folder one level deep. |
| Antigravity: model of an agent | The field `model` takes a class, `inherit`, `flash` or `pro`, never a model name. The provider resolves a class to its current model. The user picks the model of the session in the model selector. |
| Antigravity: tools of an agent | The documentation names `read_file`, `edit_file`, `write_file`, `run_command`, `search_web`, `invoke_subagent` and `send_message`. It names no search tool, so `grep` and `glob` map to no tool. An unknown tool name can hang a sub agent. |
| Antigravity: command policy of an agent | Not verified. The default `sandbox` of `commandExecutionPolicy` stays. Whether a build and a commit pass in it is open. |
| Antigravity: hook input and answer | JSON with `hookEventName` and `toolCall` on the standard input. The answer is JSON on the standard output: `decision` with `deny` or `ask` before a tool call, `injectSteps` at a session start. `antigravity_hook` maps both. |
| Antigravity: working directory of a hook | Not verified. The generated command needs the workspace root as the working directory. |
| Antigravity: hook in a sub agent | Not verified. The hook input names no sub agent, so `agent_guard` cannot apply `bash_allow` and `edit_allow`. The prompt of the agent holds them. |
| Antigravity: hook of a sub agent stop | No such event exists. |
| Antigravity: message after a tool call | Not verified. The adapter injects the text of a failed check after a write as a system message. The documentation names `injectSteps` for other events only. |
| Antigravity: ask rule | The workspace has no settings file. The hook `setup-ask` answers `ask` for a command of D1507. |
| Antigravity: environment variable in `mcp_config.json` | No expansion is documented. The generation leaves a server with `env` out and prints its name. |
| Antigravity: provider memory | Not verified. No configuration key is documented. |
| Antigravity: question tool | `ask_question` with questions, options and multiple select. |
| Each provider: an agent that starts sub agents | Not verified. The tool `agent` maps to `Agent` in Claude Code and to `invoke_subagent` in Antigravity. The prompt of the agent holds the fallback. |

## Session and delegation

Start a fresh session in the intended checkout. Run `python -m tools.progress status` when the hook did not run.
Follow `resume:` before any new operation. Use Git, the plan, problem rows and evidence to check prior work.
Do not infer a review pass from a missing report. Check the original requirements and repeat missing analysis in the open round.
Keep previous conversations, agent logs and worker outputs optional. A provider switch needs no change to the project.

For an explicit benchmark experiment, a separate runner in the template checkout may send approved historical excerpts to the selected provider.
Keep each run on one provider. Never use benchmark sessions for project work or pass them any session context.

### Agent session titles

Set the visible title at launch for each agent, including each worker in a batch.
Use the most specific work id followed by the activity. Include the plan id before a step id.
For research, use the full research id followed by a short topic. For work without an id, use a short description.

| Work | Session titles |
|---|---|
| Step | `M001-P002 S03 Implement`, `M001-P002 S03 Review`, `M001-P002 S03 Close` |
| Research | `M001-P002-R01 Input timing` |
| Plan | `M001-P002 Review`, `M001-P002 Close` |
| Milestone | `M001 Review`, `M001 Close` |

If the client cannot set or display the full title, show it in the task list or the launch report in chat.
When Codex restricts `task_name`, use a unique name with lowercase letters, digits and underscores, such as `m001_p002_s03_review`.
Keep the agent role, routing options, request marker and task text unchanged.

### Pi with Strata

Start the portable Pi launcher at the root of a trusted checkout. It sets `SETUP_PROVIDER=pi` and `SETUP_PROFILE=local`.
Use the one Strata model in the launcher. Keep Pi out of the model tables in `tools/project.toml`.
Run `python -m tools.local_status strata --provider pi` before local work. Wait for 262144 tokens of context and an idle server.
Keep GPU generation jobs idle during the session.

Pi reads `AGENTS.md` and discovers `.agents/skills`. Check that Pi loads `.pi/extensions/setup-hooks.ts`.
This extension supplies progress and memory at startup. It runs the command and file guards, write checks, read audit and timing hooks, and the sub agent stop gate.
The generated `.pi/mcp.json` and `.pi/settings.json` register the project MCP servers and the default tools.
Pi needs the runtime extensions `agent`, `AskUserQuestion` and `web` beside these files. They supply the question tool, the web tool and the sub agent tool that reads `.agents/source/agents`.
If an extension fails to load, stop before any project change. Restart Pi after an update.
The checks apply to Pi tool events. They cannot isolate processes or control arbitrary terminal commands.

### Task context

For standalone work run `python -m tools.context prepare --role main --goal "GOAL" --base HEAD`.
After a step starts, run `python -m tools.context prepare --role implementor --step S01` in its worktree. Substitute the current role and step.
The JSON index cites sources for the task, acceptance, dependencies, rules, memories and role limits. Inspect `omitted` before using its change list.
Use `--budget BYTES` to adjust the 16384-byte default. Add `--evidence FILE:START-END` for each range you want to check.
Add `--trigger NAME` for each planned change. See `prepare --help` for the names. Use `--trigger full` when the scope is uncertain.
Read the ranges in `rules` and the architecture references. Refresh the index after a change of scope or source.
`rule_bytes` compares the selected and full text of the six rule files. It excludes architecture data and agent instructions.
Only send selected evidence to excerpt workers. Keep the index in the current session. Follow all required reading and D2500.

### Routing

1. Identify the current provider from the session. Use `claude`, `codex`, `antigravity` or `pi` throughout. Never infer it from installed programs.
2. Run `python -m tools.routing capabilities --provider NAME --free-slots N`. Check the listed roles, models, hooks and tool permissions in the active client. A file or CLI cannot prove client support. Use `--no-native` if the client lacks native agents.
3. Preview a decision with `python -m tools.routing show --provider NAME --agent ROLE --tier TIER`. Treat a printed tier as the minimum. Keep it for routine work. Use the task options below to select a higher minimum when needed.
4. Before each full agent launch run `request` in the assigned worktree with the same options as `show`. The stop hook uses that worktree for the matching provider, role and invocation. Resolve any `blocked` condition first. The batch tool handles excerpt requests.
5. Put the returned `marker` alone on a line of the task. This invocation id links the request to its result. Follow D2500 for everything else. When a transcript is unavailable, ask the full agent to repeat the marker on its own final line. Keep it out of repository records.
6. Apply the route through the current provider. Never send a task to a different provider. If a binding cannot run, report it and retain the current session.
7. For Antigravity, finish a full agent with `python -m tools.agent_report finish ID --provider NAME --agent ROLE --status completed`. Use `failed` or `incomplete` where applicable. The batch tool handles these entries for workers.

| Situation | Option or action |
|---|---|
| A deterministic check suffices | Run the tool directly. |
| Independent evidence questions | Use `worker-batch` on light. For a lookup use `--task lookup`. |
| Bounded implementation | Use `--task implementation` for a standard minimum. |
| Structural decision or a high-risk review | Use `--task architecture` or `--task review` for a deep minimum. |
| Required security review | Use `--task security` with a separate full reviewer. |
| Failed verification, conflicting evidence or scope growth | Investigate the cause. Repeat `--escalate` with each applicable value from `failed-verification`, `conflicting-evidence` and `expanded-scope`. |
| Missing prerequisite | Use `--escalate missing-evidence`. Obtain the input before a new request. |
| Unresolved result at the highest tier | Narrow the question or ask the user. Keep all mandatory gates. |

Use `--profile NAME` per command or `SETUP_PROFILE` for this session only. `SETUP_PROVIDER` is a process-local default for the current client.
Keep both variables out of shared configuration. Execution profiles control dispatch. Model profiles in the project control model bindings.

| Execution profile | Dispatch |
|---|---|
| economy | Use tools first. Skip optional workers or run one at a time. |
| balanced | Default for cloud sessions. Split independent investigations when they save work. |
| fast | Fill available worker slots with independent tasks. |
| quality | Ask another worker to try to disprove high-risk findings. Preserve independent full review. |
| local | Pi with its Strata profile. Use one local model sequentially. |

Stay within the smaller of the available slots and the worker limit across concurrent batches.
The limits are four workers for Claude Code, three for Codex or Antigravity and one worker for Pi.
Reduce concurrency for rate limits, shared builds or a busy host. Workers never start workers.

| Client | Model selection |
|---|---|
| Claude Code | Use native subagents. Bind light work to Haiku when available. Check the actual model against any session overrides. |
| Codex | Start fresh agents with explicit model and effort when bound. Leave both unset for inheritance. |
| Antigravity | Select the session planner and executor in the client. Where available, use Neon or Carbon for planning and Hydrogen for execution. Keep custom agent classes separate. |
| Pi | Verify the Strata profile, the project extension and the runtime extensions. Run one local agent at a time. |

Antigravity's custom agent schema accepts `inherit`, `flash` and `pro`. Do not equate these classes with any particular current model.
Use the native planner when available. Do not duplicate its planning step through another agent.

### Local inference and GPU jobs

Use the [Pi launcher](#pi-with-strata) with the local OpenAI-compatible endpoint `http://127.0.0.1:8080/v1`.
The launcher sets `PI_CODING_AGENT_DIR` to the directory containing `models.json`.
Use the provider `strata` and the model `qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs`.
The local status check verifies the profile, service identity, loaded model and both context limits.
If the check fails, stop local tasks. Never start, stop or switch services or fall back to another provider.
For difficult tasks, narrow the scope, inspect more evidence or repeat an independent check with the same model.

In a project with a local GPU broker, run `python -m tools.local_status broker` before submitting generation jobs.
If Strata owns the GPU or the queue cannot accept work, report the blocked step. A local session must never swap out its own model.
Normal progress and routing commands make no network request.

### Worker controls

When a hook supplies the role, the pre-tool timing hook refuses every tool for `setup-explorer` and `review-worker`.
When role identity is absent, use native permissions and the no-tools role instructions. If the client cannot enforce the boundary, process excerpts sequentially in session.
Use the `worker-batch` skill for mixed jobs. Dispatch only the current wave. The tool checks the provider, source revision, citations and retry limit.
The `worker_outcomes` table in the ignored `agent-requests.sqlite3` holds the latest validation result per invocation.
The lifecycle status in `agent-runs.jsonl` cannot establish correctness. Missing or invalid replies can still receive a corrected merge.

### Measurement

Run `python -m tools.benchmark report` on the local agent log. See [Agent usage](REPORTS.md#agent-usage) for log details and Codex observations.
An unavailable measurement is unknown. A binding records intent. Only the provider can supply an observation.
When comparing models, include cost per accepted result and changes in subscription usage when available.
Keep API list prices separate from subscription charges. Mark missing measurements as unknown.
Never use logs or benchmarks as a requirement for continuing work.
See [Reports](REPORTS.md) for cross-milestone comparisons and one-off HTML pages.

## Bootstrap
`python -m tools.setup` runs once per machine and per copy of the repository.
The tools need Python 3.11 or later and Git, for a project in any language. The Mermaid check of the wiki needs Node.js.
`python -m tools.setup hooks` installs only the Git hooks. It leaves packages, line normalization, provider generation and the index unchanged.

| Step | Effect |
|---|---|
| 1 | Creates the Git repository with the branch `main` when the folder has none. |
| 2 | Installs the Python packages of `tools/requirements.txt`. This includes Vale. |
| 3 | Installs the Git pre-commit hook that runs `python -m tools.check`, and the post-checkout, post-merge and post-commit hooks that write the wiki bundle. |
| 4 | Sets `PYTHONUTF8=1` for the user on Windows. |
| 5 | Runs `git add --renormalize .` when `.gitattributes` changed. |
| 6 | Runs `python -m tools.build_wiki_bundle` and `python -m tools.provider`. |

## Provider verification

```mermaid
flowchart TD
    native[Open a native provider session] --> user{Signed-in OS user?}
    user -->|no| terminal[Open a terminal under the signed-in user]
    terminal --> native
    user -->|yes| config[Inspect effective configuration]
    config --> trust{Project and generated hooks trusted?}
    trust -->|no| review[Review and approve the generated definitions]
    review --> trust
    trust -->|yes| probes[Check startup, command refusal and saved reports]
    probes --> model[Check the selected model and effort]
```

| Step | Check |
|---|---|
| 1 | Run the native provider under the signed-in OS user. A sandbox account can load separate configuration and trust state. |
| 2 | For Codex, inspect `/status` in that native session. Confirm the project folder, effective model, effort and permissions. |
| 3 | Inspect `/hooks` in the same session. Confirm the generated source and trust each expected definition after review. Repeat discovery from a project subdirectory. |
| 4 | Verify startup output, command refusal and saved agent reports. Confirm the requested model and effort in the resulting agent. Check [Agent session titles](#agent-session-titles) in the session list, task list or launch report. |
| 5 | For each approved MCP server, check support in the provider table. Report Pi and Antigravity entries with unsupported settings explicitly. |
| 6 | Check registration in the active client. Leave trust prompts to the user. Report missing credentials or pending trust without sending data. |
| 7 | Discover the expected tool in that session. Call it on a small isolated fixture for its `used_for` task. Confirm the expected result and worktree. |
| 8 | Report verified only after that call succeeds. A generated entry means configured only. Report a failed task even when the server starts. |
