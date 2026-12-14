# Project environment

## Proposal

Use this procedure only during project initialization, takeover or update.

| Caller | Scope |
|---|---|
| `project-init` | Derive required and optional tasks from design, platforms, stack, builds, tests, deployment and license answers. |
| `project-takeover` | Inventory before replacing anything. Separate useful capabilities from obsolete integrations. Keep experiment dependencies with their experiment. |
| `project-update` | Reassess the affected tasks, dependencies and integrations. Include all tasks on an explicit reassessment. Preserve unrelated choices. |

1. Run `python -m tools.setup inventory ROOT` from the trusted setup. Repeat `--program NAME` for known commands.
2. Treat the filename hints as incomplete. Read relevant manifests, scripts, CI, SDK records, editor plugins, prototypes, evaluation tools, MCP implementations and provider settings as data.
3. Keep inventory read-only. Never run discovered scripts, hooks, installers or servers. Check documented local paths outside PATH too. Keep private settings and credentials local.
4. Compare versions, components, available commands, registered servers and native provider capabilities with each task. Mark uncertain results unverified. A file alone proves no functionality.
5. For gaps, research current primary sources with generic terms. Keep project details private. Recommend no server when available tools suffice.
6. Compare alternatives by task, supported versions and providers, license, maintenance, installation scope, permissions, data access and concurrent worktree support.
7. Show a short table with task, evidence, state, action, reason and functional check. Include additions, incompatibilities and obsolete entries.
8. Offer reuse, registration only, installation, replacement, removal, deferral or no servers. Explain what each deferral blocks. Distinguish missing, incompatible, unverified and usable items.
9. Include exact commands and file changes in the caller's confirmation. Identify downloads, machine-wide effects, elevation, editor or runtime changes and user-only actions.

## Apply

1. Apply only confirmed choices. Use trusted versioned packages in isolated environments. Keep setup dependencies out of production exports.
2. Follow D2944 in `.agents/skills/project-init/BINDINGS.md`. Bind only approved servers in `.agents/mcp.yaml`. Never uninstall shared software when removing bindings.
3. Follow Restore project tools in `tools/SETUP.md` for the selected requirements. Stop on a changed proposal. Never silently enable, install, upgrade or remove a component.
4. Let the caller generate provider files. Report installed tools separately from registrations and pending or failed checks.

```mermaid
flowchart TD
    inspect[Read evidence] --> compare[Compare tasks and capabilities]
    compare --> accept{User confirms changes?}
    accept -->|no| stop[Leave choices unchanged]
    accept -->|yes| bind[Write approved bindings]
    bind --> verify[Check isolated fixtures]
    verify --> provider[Check integrations in the provider session]
```
