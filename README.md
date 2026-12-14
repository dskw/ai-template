# AI Template

AI Template is a provider-agnostic software engineering harness for AI coding agents. It combines structured planning, multi-agent orchestration and automated verification in your repository.

You define the product and approve key decisions. The main agent breaks milestones into plans and steps. It can delegate independent questions to parallel workers while one agent at a time edits each worktree. Python tools run checks and record progress in Git.

Use Claude Code, Codex, Antigravity or Pi with local Strata. Each session uses one provider. You can switch providers between sessions and resume from the plans, review findings and test evidence without the previous chat.

## Contents
| Path | Content |
|---|---|
| `AGENTS.md` | Agent instructions for each provider |
| `.agents/` | Source of the skills, the agent definitions, the hooks and the MCP servers |
| `.claude/`, `.codex/`, `.pi/extensions/setup-hooks.ts`, `CLAUDE.md`, `.mcp.json` | Provider files that `python -m tools.provider` generates |
| `tools/` | Python tools for each state change, check and gate |
| `docs/*_CONVENTIONS.md`, `docs/REVIEW.md` | Rules for code, tests, documents and reviews |
| `docs/design/` | Your design documents |
| `docs/milestones/`, `docs/plans/` | Milestones, plans and their progress |
| `docs/wiki/` | Developer wiki of your product |

## Requirements
- Python 3.11 or later
- Git
- Node.js, for the Mermaid check of the wiki
- Claude Code, Codex, Antigravity or Pi with local Strata

Pi runs one local task at a time. Use a provider with independent agents for steps that require them. See [Pi with Strata](tools/PROVIDER.md#pi-with-strata).

## Use the template
1. Download the project ZIP and checksum from [Releases](https://github.com/dskw/ai-template/releases/latest). Verify and extract the ZIP per [Setup](tools/SETUP.md).
2. Put your design documents into `docs/design/`. Describe the product, the platforms and the stack.
3. Run `python -m tools.setup` in the project folder. It installs the Python packages and the Git pre-commit hook.
4. Start an agent session in the project folder.
5. Tell the agent to run the skill `project-init`. It confirms the bindings and replaces the unedited template README with your project overview. It preserves an existing custom README.
6. Tell the agent to run the skill `milestone-create` for your first milestone.
7. Tell the agent to run the skill `plan-create` for the features of the milestone.
8. Start a session in the worktree of the plan and run the skill `step-run` for each step.
9. Run the skill `plan-close` when no step is open. Run `milestone-close` when the milestone has no open feature and no bug.

```mermaid
flowchart TD
    init[project-init] --> milestone[milestone-create]
    milestone --> plan[plan-create]
    plan --> step[step-run for the next step]
    step --> more{Open step?}
    more -->|yes| step
    more -->|no| close[plan-close]
    close --> open{Open feature or bug?}
    open -->|yes| plan
    open -->|no| finish[milestone-close]
    finish --> milestone
```

Run `python -m tools.progress status` to see the next step.

## Your tasks
- Write and change the design documents.
- Answer the questions of the agents and approve changes to protected paths.
- Run the manual checks.
- Push the project branches and tags. The template maintainer publishes releases separately.

## More information
- [Setup and upgrades](tools/SETUP.md)
- [Provider configuration and agent delegation](tools/PROVIDER.md)
- [Setup issues](https://github.com/dskw/ai-template/issues)
- `docs/DOCS_CONVENTIONS.md`: the full procedure, the file formats and the tool reference
- `AGENTS.md`: the list of skills
