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
| Model of a tier | `model` of the agent and of the skill copy, and the model next to each tier of an agent start in the skill copy. `inherit` without a binding. `effort` of the agent when bound, and next to the model in the skill copy. A tier in a skill line takes the binding of the agent that the line names before it | Explicit model and effort at each fresh-context start. Agent files leave both unset. The printed effort uses its binding, else `low`, `medium`, `high` by tier | One local model of `[local]` for the whole session | model class `flash` or `pro` when bound, else `inherit` |
| Tool limits of an agent | `tools` list, project hook `agent_guard` with `agent_type` | Command and write guards with `agent_type`; other limits in the prompt | Command and write guards in the project extension | `tools` list, the rest stated in the prompt |

| ID | Rule |
|---|---|
| D2800 | Run `python -m tools.provider` after a change to `.agents/`, `AGENTS.md` or `[models]` outside an agent session. `python -m tools.provider check` fails when the source or `[models]` changed after the last generation. |
| D2801 | Use `.agents/cases/project-environment.md` for the first MCP choices. Change them through `project-update` only. |
| D2802 | A provider change takes effect in the next session. |

The template repository holds the provider facts for its maintainers. The delegation rules are in `docs/rulesets/SETUP_RULES.md`, section Delegation.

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

## Command decisions and audit reads

Claude uses native permission prompts. Codex lacks an equivalent hook prompt.
Ask in chat before passing a decision. On refusal or silence, stop.
After consent, only the main session may run the grant command printed by the Codex guard.
Run it alone and repeat the exact command within five minutes in the same folder and session.
The grant records one decision. The hook cannot verify chat consent or protect against a client that skips hooks.

Codex checks the transcript of the stopping agent for build calls and waits.
This requires recorded calls, session ids and terminal results. Keep waiting until the tool returns a result.
Claude checks explicit background requests. Both providers also check active runs.

The read hook of `wiki_write` refuses a read of `docs/wiki` outside a wiki window in Claude, Pi and Antigravity. The ignore file `docs/.ignore` keeps the folder out of each search above it, for each search tool that reads ignore files.
Codex reads through the shell, so no hook refuses that read. The write hook, the commit check and the step gate hold for each provider.

Claude records Read ranges. In Codex use `python -m tools.audit read <file>`.
Only a successful response with the entire framed file in the hook output earns an automatic record.
If the client omits the output or limits delivery, read every remaining line first.
Then use `python -m tools.audit record <file>`.
