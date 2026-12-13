# Provider source and generation
The source of the agent setup, its generation into the provider files and the bootstrap of a machine.
The rule D2503 of `docs/DOCS_CONVENTIONS.md` names the tiers.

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
| D2701 | `event` is `session_start`, `pre_tool_use`, `post_tool_use` or `subagent_stop`. Claude Code and Codex have `subagent_stop`; its matcher takes those provider keys and matches the agent name. A command has the form `python -m tools.<name>`. `matcher` is one string, or one string per provider with the keys `claude`, `codex`, `kilo` and `antigravity`. A provider without a key gets no such hook. |
| D2702 | `env` holds names of environment variables, never a value. A `url` entry has max one name, the bearer token. `used_for` has max 12 words. |

```yaml
- name: docs-lookup
  command: npx
  args: ["-y", "docs-lookup-server"]
  env: [DOCS_API_KEY]
  used_for: Framework documentation lookup in implementation steps
```

## Provider generation
`.agents/` and `AGENTS.md` are the source. `python -m tools.provider` generates the files of Claude Code, Codex, Kilo and Antigravity. Commit the generated files.
Antigravity reads `.agents/` itself, so its generated files lie there. It scans one level deep and never reads `.agents/source/`.

| | Claude Code | Codex | Kilo | Antigravity |
|---|---|---|---|---|
| Instructions | `CLAUDE.md` with `@AGENTS.md` | `AGENTS.md` | `AGENTS.md` | `AGENTS.md` |
| Skills | copy in `.claude/skills/` | `.agents/skills/` | `.agents/skills/` | `.agents/skills/` |
| Agents | `.claude/agents/*.md` | `.codex/agents/*.toml` | `.kilo/agents/*.md` | `.agents/agents/*.md` |
| Hooks | `.claude/settings.json` | `.codex/hooks.json` | `.kilo/plugin/setup-hooks.ts` | `.agents/hooks.json`, each command behind `antigravity_hook` |
| MCP servers | `.mcp.json` | `.codex/config.toml` | `kilo.jsonc` | `.agents/mcp_config.json` |
| Model of a tier | `model` of the agent and of the skill copy, and the model next to each tier of an agent start in the skill copy. `inherit` without a binding. `effort` of the agent when bound, and next to the model in the skill copy. A tier in a skill line takes the binding of the agent that the line names before it | Explicit model and effort at each fresh-context start. Agent files leave both unset. The printed effort uses its binding, else `low`, `medium`, `high` by tier | `model` when bound, else the model of the session | model class `flash` or `pro` when bound, else `inherit` |
| Tool limits of an agent | `tools` list, project hook `agent_guard` with `agent_type` | Command and write guards with `agent_type`; other limits in the prompt | `permission` map | `tools` list, the rest stated in the prompt |

| ID | Rule |
|---|---|
| D2800 | Run `python -m tools.provider` after a change to `.agents/`, `AGENTS.md` or `[models]` outside an agent session. `python -m tools.provider check` fails when the source or `[models]` changed after the last generation. |
| D2801 | Change an MCP server through `project-update` only. |
| D2802 | A provider change takes effect in the next session. Kilo needs `/reload`. |

Provider facts include Codex checks with CLI 0.177.3 on Windows in December 2026. No session ran in Kilo.
A row names a version only as the minimum of its fact. `python -m tools.setup` prints the installed version of each provider and warns below a minimum of its list `MINIMUMS`.
The Antigravity facts come from its documentation of December 2026. No session ran in Antigravity.

| Subject | Result |
|---|---|
| Claude Code: agent hook in the frontmatter | Not reliable. It fired in a headless session of 2.1.201. It did not fire in the VS Code extension of 2.1.322. The guard runs as a project hook. |
| Claude Code: hook input in a subagent | `agent_type` and `agent_id` since 2.1.290. A project hook runs inside each subagent. |
| Claude Code: hook of a subagent stop | `SubagentStop` with `agent_type`, `agent_transcript_path` and `stop_hook_active`. Exit code 2 keeps the subagent working with the error text. Read in the documentation, not run. |
| Claude Code: effort of an agent | The field `effort` of the agent definition, with `low`, `medium`, `high`, `xhigh` or `max`. An effort of the agent start overrides it since 2.1.292. The variable `CLAUDE_CODE_EFFORT_LEVEL` overrides both. Read in the documentation of December 2026. |
| Claude Code: run log of an agent | The stop hook reads the model, the tokens and the times from `agent_transcript_path` and adds one line to `agent-runs.jsonl` of the milestone logs. The seconds count the time from the line before to each line of the model. An effort of the agent start is not in the hook input. |
| Claude Code: environment variable in `.mcp.json` | `${NAME}` in `command`, `args`, `env`, `url` and `headers`. |
| Claude Code: provider memory | `autoMemoryEnabled: false` in `.claude/settings.json`. |
| Claude Code: question tool | `AskUserQuestion`, one to four questions, two to four options, multiple select. |
| Claude Code: ask rule | `permissions.ask` in `.claude/settings.json` with `Bash(* --answer *)`, one rule for the variable of a tool commit and three rules for an import of the tools. It asks in each permission mode and for a command inside a compound command. |
| Claude Code: prompt for `cd` with `git` | Not verified. A built-in check is the likely cause: it asks in each permission mode for one command line with `cd` and `git`. An agent in a worktree runs `git -C <worktree>`. |
| Codex and Kilo: ask rule | Not generated. The rule D1503 is the only protection there. |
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
| Kilo: line offset of the read tool | Not verified. The audit counts an offset as the first line from 1. |
| Codex: provider memory | `[features] memories`, off by default. |
| Codex: question tool | Use the question tool available in the session. Some sessions expose `request_user_input_async`. Ask in text when none exists. |
| Kilo: provider memory | Off by default. No configuration key exists. |
| Kilo: Claude Code compatibility | No configuration key exists. It is a setting of the VS Code extension. Keep it off. |
| Kilo: session start | No plugin event adds text to a new session. The `AGENTS.md` instruction applies. |
| Kilo: plugin dependencies | The plugin has none. Kilo installs its own plugin package at startup. |
| Kilo: question tool | Not verified. Ask in text when the session has no question tool. |
| Codex and Kilo: the field `tier` of a skill | Not verified. They read the source skill, which names a tier and no model. The main session reads the model of the tier in `[models]`. |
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
| Each provider: an agent that starts sub agents | Not verified. The tool `agent` maps to `Agent` in Claude Code, to the permission `task` in Kilo and to `invoke_subagent` in Antigravity. The prompt of the agent holds the fallback. |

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
| 4 | Verify startup output, command refusal and saved agent reports. Confirm the requested model and effort in the resulting agent. |
