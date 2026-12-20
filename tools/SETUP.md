# Install and update the AI setup

Use the project ZIP from [the latest stable release](https://github.com/dskw/ai-template/releases/latest).
The source archives contain the template maintenance tools.

## Install

1. Download `ai-template-X.Y.Z.zip` and `ai-template-X.Y.Z.sha256` into one folder. Replace X.Y.Z with the release number.
2. Compare `Get-FileHash ai-template-X.Y.Z.zip -Algorithm SHA256` with the checksum. On Linux use `sha256sum -c ai-template-X.Y.Z.sha256`.
3. Extract the verified ZIP into an empty project folder. Keep `tools/setup.lock` under version control. It records the repository, version and exact template commit.
4. Add the design, run `python -m tools.setup` and start `project-init`. Follow provider verification (rules D2545 to D2549 of `docs/rulesets/SETUP_RULES.md`) under the account that runs the agent.

## Restore project tools

On another machine, review the trusted checkout and run `python -m tools.setup` for template prerequisites.
This regenerates approved provider configuration. Follow provider verification (rules D2545 to D2549 of `docs/rulesets/SETUP_RULES.md`) for MCP access.
Use the existing project choices without a new selection interview.

1. Run `python -m tools.setup restore` for a preview. Append requirement names to limit the scope.
2. Review those tables in `tools/project.toml` and their scripts. Confirm local permissions and the effects on this machine before execution.
3. Use the same command with `--verify DIGEST` for checks alone or `--apply DIGEST` for approved installations and checks.
4. If inputs change, review a new preview. For interruption or missing permissions, resolve the cause and repeat the approved command.
5. For an incompatible version, select the correct installation locally. Use `project-update` to change any project choice.

Use the digest from the preview. It covers the selected definitions, explicit input files and local overrides.
The tool runs argument lists in table order in temporary folders. It stops on the first failure and never prints child output.
Use a trusted PATH. Set `SETUP_TOOL_NAME` to an absolute executable to override the probe program, with NAME in upper case.
Set the provider's PATH separately for bare MCP commands.

| Binding | Contract |
|---|---|
| `probe` | Print only the installed version and exit zero. Exit 3 only for a missing component. A missing program on PATH also counts as missing. Use an adapter for other formats. |
| `install` | Use `{version}` for the exact release. Make partial installs safe to resume. Omit for manual setup. Only missing requirements trigger this command. |
| `verify` | Check a small functional fixture in the temporary working directory. Return zero only for the expected result. Use `{tool}` for the probe program. |
| All commands | Start with a program name. Pass each checkout input as `{root}/relative/file`. Use separate arguments for placeholders. Keep credentials in the environment. |

## Existing repository

Start `project-takeover` in a separate template checkout or an empty folder with the verified release.
Keep the ZIP and its checksum outside the target repository. Never extract the ZIP over a project.
Read [the procedure](../.agents/skills/project-takeover/SKILL.md) before the preview.

```text
python -m tools.project_takeover preview --target PROJECT --zip RELEASE.zip
```

For an installed setup use Update. For an installation without a lock, use the [template release guide](https://github.com/dskw/ai-template/blob/main/docs/RELEASING.md).
The project owner shares the baseline tag. Collaborators use `git fetch origin tag template-takeover` before checks.
Compare its commit with the agreed starting revision. Never recreate the tag from a later checkout.

## Update

Use `setup-update` in the main project checkout. A normal session makes no update request.
The updater reads public releases without a GitHub login. The project keeps working offline.

| Command after `python -m tools.setup_update` | Result |
|---|---|
| `check` | Compare version numbers |
| `diff` | Preview file changes, conflicts, each migration and each instruction step |
| `apply` | Run each migration of `tools/migrations/` in version order. Commit once per version. Verify and commit the upgrade with the new lock |
| `resolve` | Verify each step of the pending `tools/migrations/X.Y.Z.md`, commit the work and clear `pending` in the lock |

For a repeatable preview and installation, pass `--zip PATH` to both commands. Use the approved release ZIP and its adjacent checksum.
For offline use add `--base PATH` with the installed release ZIP and its checksum.
The default preview estimates provider changes from the releases. For exact results use `diff --zip PATH --trust-preview` only with a trusted ZIP.
That option runs the incoming generator locally. Review changes to settings, permissions, hooks and MCP servers before applying.
Use only files from a trusted release. A checksum detects damaged files. It cannot establish who published them.

Work on the main branch when no milestone runs. Use `--allow-milestone` on the open milestone branch with explicit approval.
Keep plan worktrees unchanged until their normal sync. The main checkout must be clean. Unrelated linked worktrees can keep local changes.
If another checkout shares the target branch, switch that checkout to a different branch before the update.

The installed updater can refuse the lock schema or ask you to close linked worktrees.
Then extract the trusted, verified new release ZIP into an empty folder outside the project.
From that folder, preview the update with the command below. Use absolute paths for the main checkout and the same ZIP.
Review the preview before you run the second command.

```text
python -m tools.setup_update diff --target PROJECT --zip ZIP
python -m tools.setup_update apply --target PROJECT --zip ZIP
```

`tools/setup_manifest.toml` defines which files the release owns.
The updater compares the installed release, the local files and the new release.
It preserves local skills, project bindings, MCP servers, rules, plans and memories. It regenerates provider files from the merged sources.
A migration moves or removes project files and mixed files. The merge follows a move, so local edits survive it.
A failed update returns the checkout to its starting commit. A failed `resolve` keeps the pending field. The updater refuses the next release while a migration is pending.
For a conflict, compare all three copies. Preserve the project behavior in a separate reviewed change and repeat the preview.
Use `project-update` for binding decisions. Restart the provider after an update and inspect changed hooks.

## Restore an installation

To undo a completed upgrade, check the working tree and the update commits. Revert each `Setup` commit of the upgrade with `git revert COMMIT` on the same branch, newest first.
This restores the matching lock and provider files. Resolve any intervening changes explicitly. Run `python -m tools.provider check` and `python -m tools.check`.

## Report a problem

Run [setup-finding](../.agents/skills/setup-finding/SKILL.md) for a shared defect or improvement. Decide by cause before any public lookup.
Keep policies in `docs/rulesets/PROJECT_RULES.md` with user approval. Use `project-update` for local tools and bindings. Keep product work in the project.
For a mixed case, report only the generic failure. Remove names, private paths, code, transcripts, logs and credentials.

Use an authenticated GitHub CLI for [template issues](https://github.com/dskw/ai-template/issues).
The reporting command checks the latest release and searches open and closed issues locally. No search terms leave the project.
It reuses an issue, adds new evidence or creates one issue with category and provider labels. It reports missing labels for a maintainer.
Record the verified number and link. Reporting needs no routine confirmation. Host restrictions still apply.
If blocked, report the cause and retry pending drafts at the next reporting opportunity. Check for an earlier submission first.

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
