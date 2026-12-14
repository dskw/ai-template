# Install and update the AI setup

Use the project ZIP from [the latest stable release](https://github.com/dskw/ai-template/releases/latest).
The source archives contain the template maintenance tools.

## Install

1. Download `ai-template-X.Y.Z.zip` and `ai-template-X.Y.Z.sha256` into one folder. Replace X.Y.Z with the release number.
2. Compare `Get-FileHash ai-template-X.Y.Z.zip -Algorithm SHA256` with the checksum. On Linux use `sha256sum -c ai-template-X.Y.Z.sha256`.
3. Extract the verified ZIP into an empty project folder. Keep `tools/setup.lock` under version control. It records the repository, version and exact template commit.
4. Add the design, run `python -m tools.setup` and start `project-init`. Follow [provider verification](PROVIDER.md) under the account that runs the agent.

## Upgrade from version 2

Version 3 replaces Kilo with [Pi for Strata](PROVIDER.md#pi-with-strata). Pi takes its model from the launcher.
If the old project has `[models.kilo]` or a Kilo profile, use its existing `project-update` skill to remove those tables before the upgrade.
Regenerate the old provider files and commit the binding change first. The updater checks those files against their source before it retires them.
Keep personal settings and caches separate. The upgrade removes only the generated files in the old manifest.

## Update

Use `setup-update` in the main project checkout. A normal session makes no update request.
The updater reads public releases without a GitHub login. The project keeps working offline.

| Command after `python -m tools.setup_update` | Result |
|---|---|
| `check` | Compare version numbers |
| `diff` | Preview file changes and conflicts |
| `apply` | Verify and commit the upgrade with the new lock |

For a repeatable preview and installation, pass `--zip PATH` to both commands. Use the approved release ZIP and its adjacent checksum.
For offline use add `--base PATH` with the installed release ZIP and its checksum.
The default preview estimates provider changes from the releases. For exact results use `diff --zip PATH --trust-preview` only with a trusted ZIP.
That option runs the incoming generator locally. Review changes to settings, permissions, hooks and MCP servers before applying.
Use only files from a trusted release. A checksum detects damaged files. It cannot establish who published them.

Work on the main branch when no milestone runs. Use `--allow-milestone` on the open milestone branch with explicit approval.
Keep plan worktrees unchanged until their normal sync. The updater requires a clean checkout.

`tools/setup_manifest.toml` defines which files the release owns.
The updater compares the installed release, the local files and the new release.
It preserves local skills, project bindings, MCP servers, rules, plans and memories. It regenerates provider files from the merged sources.
For a conflict, compare all three copies. Preserve the project behavior in a separate reviewed change and repeat the preview.
Use `project-update` for binding decisions. Restart the provider after an update and inspect changed hooks.

## Restore an installation

To undo a completed upgrade, check the working tree and the update commit. Revert that commit with `git revert COMMIT` on the same branch.
This restores the matching lock and provider files. Resolve any intervening changes explicitly. Run `python -m tools.provider check` and `python -m tools.check`.

## Report a problem

Run `setup-finding` to prepare a private draft. Review each public search and submission first.
Keep names, local paths, private code, logs, credentials and transcripts out of [public issues](https://github.com/dskw/ai-template/issues).
Use the GitHub CLI for authenticated operations. No GitHub runner or paid service is necessary.

```mermaid
flowchart TD
    check[Check release] --> current{Current?}
    current -->|yes| done[Done]
    current -->|no| preview[Preview changes]
    preview --> safe{Clean merge and approval?}
    safe -->|no| stop[Keep installed version]
    safe -->|yes| verify[Regenerate and verify]
    verify --> pass{Checks pass?}
    pass -->|yes| commit[Commit setup and lock]
    pass -->|no| stop
```
