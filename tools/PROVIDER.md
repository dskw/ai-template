# Provider source and generation
The source of the agent setup, its generation into the provider files and the bootstrap of a machine.
The rule D2503 of `docs/DOCS_CONVENTIONS.md` names the tiers.

## Source schema
| File | Fields |
|---|---|
| `.agents/skills/[NAME]/SKILL.md` | Frontmatter: `name` equal to the folder name, `description`, optional `tier`. |
| `.agents/agents/[NAME].md` | Frontmatter: `name` equal to the file name, `description`, `tier`, `tools`, optional `bash_allow`, optional `edit_allow`. The body is the prompt. |
| `.agents/hooks.yaml` | List of entries: `event`, `matcher`, `command`, `timeout` in seconds. |
| `.agents/mcp.yaml` | List of entries: `name`, `command` or `url`, optional `args`, optional `env`, `used_for`. |

| ID | Rule |
|---|---|
| D2700 | `tier` is `light`, `standard` or `deep`, as D2503 names it. A skill without `tier` runs on the model of the session. `tools` is a subset of `read edit write bash grep glob web agent`. The tool `agent` lets the agent start sub agents. `bash_allow` is a list of command prefixes. When the last word of an item holds `*`, each further word of the command matches that glob, and at least one follows. `edit_allow` is a list of globs. |
| D2701 | `event` is `session_start`, `pre_tool_use`, `post_tool_use` or `subagent_stop`. Only Claude Code has `subagent_stop`, so its matcher has the key `claude` only and matches the agent name. A command has the form `python -m tools.<name>`. `matcher` is one string, or one string per provider with the keys `claude`, `codex` and `kilo`. A provider without a key gets no such hook. |
| D2702 | `env` holds names of environment variables, never a value. A `url` entry has max one name, the bearer token. `used_for` has max 12 words. |

```yaml
- name: docs-lookup
  command: npx
  args: ["-y", "docs-lookup-server"]
  env: [DOCS_API_KEY]
  used_for: Framework documentation lookup in implementation steps
```

## Provider generation
`.agents/` and `AGENTS.md` are the source. `python -m tools.provider` generates the files of Claude Code, Codex and Kilo. Commit the generated files.

| | Claude Code | Codex | Kilo |
|---|---|---|---|
| Instructions | `CLAUDE.md` with `@AGENTS.md` | `AGENTS.md` | `AGENTS.md` |
| Skills | copy in `.claude/skills/` | `.agents/skills/` | `.agents/skills/` |
| Agents | `.claude/agents/*.md` | `.codex/agents/*.toml` | `.kilo/agents/*.md` |
| Hooks | `.claude/settings.json` | `.codex/hooks.json` | `.kilo/plugin/setup-hooks.ts` |
| MCP servers | `.mcp.json` | `.codex/config.toml` | `kilo.jsonc` |
| Model of a tier | `model` of the agent and of the skill copy, and the model next to each tier of an agent start in the skill copy. `inherit` without a binding | `model` when bound, reasoning effort `low`, `medium`, `high` | `model` when bound, else the model of the session |
| Tool limits of an agent | `tools` list, project hook `agent_guard` with `agent_type` | stated in the prompt only | `permission` map |

| ID | Rule |
|---|---|
| D2800 | Run `python -m tools.provider` after a change to `.agents/`, `AGENTS.md` or `[models]` outside an agent session. `python -m tools.provider check` fails when the source or `[models]` changed after the last generation. |
| D2801 | Change an MCP server through `project-update` only. |
| D2802 | A provider change takes effect in the next session. Kilo needs `/reload`. |

Provider facts, checked against the provider documentation in November 2026. The machines of the checks had Claude Code 2.1.201 and 2.1.322. They had no Codex and no Kilo.

| Subject | Result |
|---|---|
| Claude Code: agent hook in the frontmatter | Not reliable. It fired in a headless session of 2.1.201. It did not fire in the VS Code extension of 2.1.322. The guard runs as a project hook. |
| Claude Code: hook input in a subagent | `agent_type` and `agent_id` since 2.1.290. A project hook runs inside each subagent. |
| Claude Code: hook of a subagent stop | `SubagentStop` with `agent_type`, `agent_transcript_path` and `stop_hook_active`. Exit code 2 keeps the subagent working with the error text. Read in the documentation, not run. |
| Claude Code: environment variable in `.mcp.json` | `${NAME}` in `command`, `args`, `env`, `url` and `headers`. |
| Claude Code: provider memory | `autoMemoryEnabled: false` in `.claude/settings.json`. |
| Claude Code: question tool | `AskUserQuestion`, one to four questions, two to four options, multiple select. |
| Claude Code: ask rule | `permissions.ask` in `.claude/settings.json` with `Bash(* --answer *)`, one rule for the variable of a tool commit and three rules for an import of the tools. It asks in each permission mode and for a command inside a compound command. |
| Claude Code: prompt for `cd` with `git` | Not verified. A built-in check is the likely cause: it asks in each permission mode for one command line with `cd` and `git`. An agent in a worktree runs `git -C <worktree>`. |
| Codex and Kilo: ask rule | Not generated. The rule D1503 is the only protection there. |
| Codex: agent sandbox | An agent file cannot set `sandbox_mode`. An agent inherits the sandbox of the session. |
| Codex: hooks | `[features] hooks`, on by default. The trust of the project and `/hooks` are necessary. |
| Codex: hooks on Windows | Not verified. |
| Codex: read hook | Not generated. Codex reads a file through the shell, so no hook sees a whole read. The reviewer of an audit runs `python -m tools.audit record <file>`. |
| Kilo: line offset of the read tool | Not verified. The audit counts an offset as the first line from 1. |
| Codex: provider memory | `[features] memories`, off by default. |
| Codex: question tool | `request_user_input` works in plan mode only. Ask in text. |
| Kilo: provider memory | Off by default. No configuration key exists. |
| Kilo: Claude Code compatibility | No configuration key exists. It is a setting of the VS Code extension. Keep it off. |
| Kilo: session start | No plugin event adds text to a new session. The `AGENTS.md` instruction applies. |
| Kilo: plugin dependencies | The plugin has none. Kilo installs its own plugin package at startup. |
| Kilo: question tool | Not verified. Ask in text when the session has no question tool. |
| Codex and Kilo: the field `tier` of a skill | Not verified. They read the source skill, which names a tier and no model. The main session reads the model of the tier in `[models]`. |
| Each provider: an agent that starts sub agents | Not verified. The tool `agent` maps to `Agent` in Claude Code and to the permission `task` in Kilo. The prompt of the agent holds the fallback. |

## Bootstrap
`python -m tools.setup` runs once per machine and per copy of the repository.
The tools need Python 3.11 or later and Git, for a project in any language. The Mermaid check of the wiki needs Node.js.

| Step | Effect |
|---|---|
| 1 | Creates the Git repository with the branch `main` when the folder has none. |
| 2 | Installs the Python packages of `tools/requirements.txt`. This includes Vale. |
| 3 | Installs the Git pre-commit hook that runs `python -m tools.check`, and the post-checkout, post-merge and post-commit hooks that write the wiki bundle. |
| 4 | Sets `PYTHONUTF8=1` for the user on Windows. |
| 5 | Runs `git add --renormalize .` when `.gitattributes` changed. |
| 6 | Runs `python -m tools.build_wiki_bundle` and `python -m tools.provider`. |
