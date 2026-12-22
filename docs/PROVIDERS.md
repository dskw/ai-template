# Provider facts
Maintainer notes of the template. This file does not ship to a project.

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
| Agent timing | Compare `request_to_record_ms` in the benchmark for matched requests. The setup clock includes queue time and delays before recording. Unmatched runs lack this interval. |
| Transcript timing | Codex sums task durations. Claude and Pi sum the intervals from the preceding event to each assistant message. Compare these within one provider only. Coverage counts observed intervals and cannot detect events absent from the transcript without a trace. Partial totals appear only in `partial_ms`. Older records have unknown coverage. |
| Billing | Null cost and quota mean unknown. Rate limits show snapshots. They do not measure subscription charges. |
| Codex: run measurements | The rollout file names model and effort in each `turn_context` record and `duration_ms` in each `task_complete` event. Checked in a rollout file of December 2026. |
| Pi: run measurements | The reader takes the field `usage` of each assistant message of the session file. No Pi session file was available for a check. A run without tokens records the gap. |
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
| Codex: read hook | Not generated. Codex reads a file through the shell, so no hook sees a whole read. The reviewer of an audit runs `python -m tools.audit record <file>`. No hook refuses a read of `docs/wiki`. The write hook, the commit check, the step gate and the context index keep the wiki rules. |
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
| Antigravity: environment variable in `mcp_config.json` | The documentation names no expansion. The generation leaves a server with `env` out and prints its name. |
| Antigravity: provider memory | Not verified. The documentation names no configuration key. |
| Antigravity: question tool | `ask_question` with questions, options and multiple select. |
| Claude Code: an agent that starts agents | Three layers below the main session. A probe of December 2026 started an agent of a defined role at the second layer. The agent of the third layer had no `Agent` tool. `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` changes the depth, read in the documentation. |
| Claude Code: hook input at the second layer | `agent_type` names the role there. A probe of December 2026 ran a native `lead` that started an implementor and a reviewer. The command guard and the edit guard refused the reviewer there by its own lists. |
| Claude Code: question tool in a subagent | Not available, read in the documentation. A parent resumes a finished subagent with `SendMessage`. |
| Codex: an agent that starts agents | Two layers, reported from project work of December 2026. The documentation names no depth. `agents.max_concurrent_threads_per_session` caps the open agent threads without the primary. |
| Antigravity: an agent that starts agents | Ten layers in the documentation, no run. The tool `agent` maps to `invoke_subagent`. The hook input names no sub agent, so the orchestrator write guard stays off there. |
| Pi: an agent that starts agents | The template runs one main session. `DEPTH` of `tools/routing.py` holds the layers per provider. |

## Local model notes
The default of the `[local]` binding is the portable Strata profile of one machine: the endpoint `http://127.0.0.1:8080`, the model `strata/qwen4-35b-a3b-custom-qwen4-abliterated-iq3-xxs` and 262144 tokens of context. A project binds other values in `tools/project.toml`.
The launcher sets `PI_CODING_AGENT_DIR` to the folder with `models.json`, provider `strata`. `python -m tools.local_status strata` verifies the profile, the service identity, the loaded model and both context limits.
Normal progress and routing commands make no network request.
Pi reads `AGENTS.md` and discovers `.agents/skills`. The generated `.pi/extensions/setup-hooks.ts` supplies progress and memory at startup. It runs the command and file guards, the write checks, the read audit, the timing hooks and the sub agent stop gate. The generated `.pi/mcp.json` and `.pi/settings.json` register the MCP servers and the default tools. Its checks apply to Pi tool events and cannot isolate processes or control arbitrary terminal commands.

## Worker records
The pre-tool timing hook refuses every tool for `setup-explorer` and `review-worker` when a hook supplies the role. The table `worker_outcomes` of the ignored `agent-requests.sqlite3` holds the latest validation result per invocation. `python -m tools.benchmark report` reads the local agent log. See `tools/REPORTS.md` for its details and the Codex observations.

## Provider verification flow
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
The rules D2545 to D2549 of `docs/rulesets/SETUP_RULES.md` hold the steps.

| Provider | Model source | Effort source |
|---|---|---|
| Claude Code | No environment variable names the model. The input of the SessionStart hook holds `model`. | `CLAUDE_EFFORT` or `CLAUDE_CODE_EFFORT_LEVEL` when set. |
| Codex | No environment variable. The `turn_context` records of the rollout file hold the model. | The `turn_context` records of the rollout file. |
| Pi | No source verified. | No source verified. |
| Antigravity | No source verified. | No source verified. |
