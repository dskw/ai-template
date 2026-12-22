# Install and update the AI setup

Use the project ZIP from [the latest stable release](https://github.com/dskw/ai-template/releases/latest).
The source archives contain the template maintenance tools.

## Install

1. Download `ai-template-X.Y.Z.zip` and `ai-template-X.Y.Z.sha256` into one folder. Replace X.Y.Z with the release number.
2. Compare `Get-FileHash ai-template-X.Y.Z.zip -Algorithm SHA256` with the checksum. On Linux use `sha256sum -c ai-template-X.Y.Z.sha256`.
3. Extract the verified ZIP into an empty project folder. Keep `tools/setup.lock` under version control. It records the repository, version and exact template commit.
4. Add the design, run `python -m tools.setup` and start `project-init`. Follow provider verification (rules D2545 to D2549 of `docs/rulesets/SETUP_RULES.md`) under the account that runs the agent.

## Restore project tools

On another machine, review the trusted checkout and run `python -m tools.setup`. Existing project choices stay; no new interview runs.

1. Run `python -m tools.setup restore [NAME ...]` for a preview. Names limit the scope.
2. Review the tables in `tools/project.toml` and their scripts. Confirm local permissions and effects on this machine.
3. Run the same command with `--verify DIGEST` for checks alone or `--apply DIGEST` for approved installations and checks. The digest covers the selected definitions, input files and local overrides.
4. When inputs change, review a new preview. After an interruption, resolve the cause and repeat the approved command.
5. For an incompatible version, select the correct installation locally. Use `project-update` to change a project choice.

Use a trusted PATH. Set `SETUP_TOOL_NAME` (NAME in upper case) to an absolute executable to override the probe program. Set the provider's PATH separately for bare MCP commands.

| Binding | Contract |
|---|---|
| `version` | Optional. Restore refuses each other probed version. Without it, restore accepts each probed version that passes `verify`, and no command uses `{version}`. |
| `probe` | Print only the installed version and exit zero. Exit 3 only for a missing component. A missing program on PATH also counts as missing. Use an adapter for other formats. |
| `install` | With a bound `version`, use `{version}` for the exact release. Make partial installs safe to resume. Omit for manual setup. Only missing requirements trigger this command. |
| `verify` | Check a small functional fixture in the temporary working directory. Return zero only for the expected result. Use `{tool}` for the probe program. |
| All commands | Start with a program name. Pass each checkout input as `{root}/relative/file`. Use separate arguments for placeholders. Keep credentials in the environment. |

## Existing repository

Start `project-takeover` in a separate template checkout or an empty folder with the verified release. Keep the ZIP and its checksum outside the target repository.

```text
python -m tools.project_takeover preview --target PROJECT --zip RELEASE.zip
```

For an installed setup use Update. For an installation without a lock, use the [template release guide](https://github.com/dskw/ai-template/blob/main/docs/RELEASING.md).
The project owner shares the baseline tag. Collaborators run `git fetch origin tag template-takeover` and compare its commit with the agreed starting revision. Never recreate the tag from a later checkout.

## Update

Use `setup-update` in the main project checkout. The updater reads public releases without a GitHub login.

| Command after `python -m tools.setup_update` | Result |
|---|---|
| `check` | Compare version numbers |
| `diff` | Preview file changes, conflicts, each migration and each instruction step |
| `apply` | Run each migration of `tools/migrations/` in version order. Commit once per version. Verify and commit the upgrade with the new lock |
| `resolve` | Verify each step of the pending `tools/migrations/X.Y.Z.md`, commit the work and clear `pending` in the lock |

| Option | Effect |
|---|---|
| `--zip PATH` | Use the approved release ZIP and its adjacent checksum. Pass it to `diff` and `apply`. |
| `--base PATH` | Offline use. Names the installed release ZIP and its checksum. |
| `--trust-preview` | With `diff`: exact provider changes. It runs the incoming generator locally, so use it only with a trusted ZIP. |
| `--allow-milestone` | Update on the open milestone branch. Needs explicit approval. |

The updater compares the installed release, the local files and the new release, as `tools/setup_manifest.toml` defines.
It preserves local skills, project bindings, MCP servers, rules, plans and memories, and regenerates provider files from the merged sources.
A migration moves or removes project files and mixed files. The merge follows a move, so local edits survive it.
A failed update returns the checkout to its starting commit. A failed `resolve` keeps the pending field. The updater refuses the next release while a migration is pending.
A checksum detects damaged files. It cannot establish who published them.

The installed updater can refuse the lock schema or ask to close linked worktrees. Then extract the verified new ZIP into an empty folder outside the project and run from there:

```text
python -m tools.setup_update diff --target PROJECT --zip ZIP
python -m tools.setup_update apply --target PROJECT --zip ZIP
```

## Restore an installation

To undo a completed upgrade, revert each `Setup` commit of it with `git revert COMMIT`, newest first, on the same branch.
Resolve intervening changes explicitly. Run `python -m tools.provider check` and `python -m tools.check`.

## Report a problem

Run [setup-finding](../.agents/skills/setup-finding/SKILL.md) for a shared defect or improvement. It classifies by cause and files one issue in [template issues](https://github.com/dskw/ai-template/issues).

```mermaid
flowchart TD
    check[Check release] --> current{Current?}
    current -->|yes| done[Done]
    current -->|no| preview[Preview changes]
    preview --> safe{Clean merge and approval?}
    safe -->|no| stop[Keep installed version]
    safe -->|yes| migrate[Run migrations, one commit per version]
    migrate --> verify[Regenerate and verify]
    verify --> pass{Checks pass?}
    pass -->|yes| commit[Commit setup and lock]
    commit --> pending{Instruction file?}
    pending -->|yes| resolve[Work through its steps and resolve]
    pending -->|no| done
    pass -->|no| stop
```
