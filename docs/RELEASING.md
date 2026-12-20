# Maintain the AI template

Only the template checkout holds the release and issue maintenance skills.
Use Python, Git and the GitHub CLI on this machine. Keep GitHub Actions disabled.
This repository uses no workflows, runners, hosted builds or package registry.
See [Setup](../tools/SETUP.md) for the installation procedure.

## Triage

Use [Issues](https://github.com/dskw/ai-template/issues) for the decision history. A new report starts open without a decision label.
Read only the issues in scope. Check closed issues and the latest release before accepting a duplicate.
Use the repository name `dskw/ai-template` in each GitHub command.

Skip public actions for review-only or local-only requests.
Otherwise use `gh issue edit` to apply labels to each selected issue without asking for approval.
Choose one category and the affected providers from the [issue form](../.github/ISSUE_TEMPLATE/setup-finding.yml).
Omit provider labels for a provider-independent finding. Preserve unrelated labels.

| Decision | Action |
|---|---|
| Accept | Add `accepted` and remove `deferred` if present. Keep the issue open until release. |
| Defer | Add `deferred` and remove `accepted` if present. |
| Reject | Remove `accepted` and `deferred` if present. After approval, explain the reason and close as `not planned`. Link the original for duplicates. |

Verify the labels with `gh issue view NUMBER --repo dskw/ai-template --json labels`.
Require approval for any other public triage action. Use `gh issue close` for rejection.
A GitHub milestone can group issues for one release.
Use `setup-apply` to implement fixes and run `setup-release` in the same session.
Approval to apply specific fixes includes their push and release unless the user limits the request.
Keep fixes independent of the project that reported them.
Include a reference such as `Refs #123` in the commit. Close accepted issues only after successful publication.
Run `python -m tools.setup hooks` in each template clone before the first commit.
The `commit-msg` hook adds the D2608 summary to the message. Search with `git log --grep="^Template growth" --format=full` or replace the pattern with a rule id.
The hook also requires the line `Applied by: <provider>, <model>, effort <effort>` or `Applied by: human` (D2609).

## Distribution

`tools/setup_manifest.toml` lists paths by ownership. A final slash covers descendants. The first matching group in this table wins.

| Group | Meaning |
|---|---|
| template | Exclude maintenance tools, issue forms and maintenance skills |
| generated | Generate provider outputs from source during export and upgrade |
| mixed | Merge shared files that can contain project changes |
| project | Seed new projects only |
| setup | Install and upgrade shared sources with a three-way merge |

The export omits unlisted paths. It maps the update skill from `tools/distribution/` into the project.
The release tool reads committed files. Keep private data, project bindings and credentials out of the template.
The project ZIP records the source commit in its lock. Keep tags and published assets unchanged.

Run [model and workflow trials](../tools/benchmarks/BENCHMARK.md) in the template checkout.
The release check runs the offline trial tests. Projects keep [usage and milestone reports](../tools/REPORTS.md).

## Existing projects

For a repository without this template, use [project-takeover](../tools/SETUP.md#existing-repository).
Use the following procedure only for an earlier template installation without a lock.

1. Confirm which template commit supplied the installation. Compare the project setup against that commit. Keep project extensions and bindings.
2. Run `python -m tools.setup_release baseline REVISION --out DIR` in the template. Use the full historical commit hash.
3. Keep the synthetic `ai-template-0.0.0.zip` and checksum local. This ZIP supplies the merge base for an installation without a lock.
4. In the template run `python -m tools.setup_update diff --target PROJECT --base BASE.zip --zip RELEASE.zip --trust-preview` with trusted local files.
5. Review the diff. Resolve conflicting local changes first. Repeat with `apply` in place of `diff` and omit `--trust-preview` after approval.
6. Verify the lock and the project-specific provider outputs. Each later upgrade uses the project copy of the updater.

## Release

Run `python -m tools.setup_release_wiki` before each release and after changes to wiki routes.
Use a machine with Python Playwright and Google Chrome.
The test opens a temporary wiki from disk and a local HTTP server.
It follows links and opens fresh bookmarks at narrow and wide widths.
Check the article title, heading position, figure and caption if a case fails.
Keep this test separate from project checks.

1. Run `python -m tools.setup_release suggest`. Use a patch for fixes, a minor version for compatible features and a major version for breaking changes.
2. Run `python -m tools.setup_release export VERSION --out DIR` for a local project ZIP only.
3. For publication, use `setup-release` on clean `main`. Run `python -m tools.setup_release check VERSION --out DIR`. Use a folder outside the checkout or `docs/milestones/tmp/releases`.
4. Add `--issue NUMBER` once per verified fix. Use `--previous ZIP` for the previous release unless the output folder already holds it and its checksum.
   The check also upgrades a project of version 4.0.0, which it builds from the tag. Add `--no-migration REASON` for a major version without a migration.
5. Check the fresh installation and upgrade results. Review Claude Code, Codex, Pi and Antigravity outputs, including hooks, models, skills and MCP configuration.
6. Show the user the release preview. Ask for publication approval unless the user's `setup-apply` approval covers the entire preview. Use the approval digest only with those inputs.
7. After approval, use `publish` with the same arguments and `--approve DIGEST`. The tool checks again, pushes the branch and tag, publishes the assets and closes the listed issues.
8. Verify the release on GitHub. If publication stops, check the remote branch, tag, assets and issues before retrying the same release. Never force a push.

A move, a removal or a rewrite of a project file or a mixed file needs a migration in `tools/migrations/`. Setup files come from the release.
The installed runner executes the scripts of a newer release. A change of the script contract in `tools/migrate.py` raises the lock schema.

| ID | Rule |
|---|---|
| MIG01 | A mechanical change ships `X.Y.Z.py` for its release. A release without such a change ships no script. |
| MIG02 | The script declares `MOVED = {source: target}` and `REMOVED = [path]` as literals. The updater moves the files and merges along each move. A release ships no file at a path that a migration takes away. |
| MIG03 | The script defines `check(root)` and `apply(root)`. `check` returns each open change. `apply` is safe to repeat and writes inside `root` only. It imports the standard library only. |
| MIG04 | A change that needs judgment ships `X.Y.Z.md`: the title `# Migration X.Y.Z` and one table Step, Condition, Action, Verification. Max 4096 bytes. |
| MIG05 | Each verification is one `python -m tools.<name>` command. It passes when the condition does not hold. |
| MIG08 | The updater runs each script of the chain first, with one commit per version. A script never depends on an instruction step. |
| MIG13 | A released migration file never changes. The release check compares it with the previous ZIP. A new file names the release version. |
| MIG15 | A major version ships a migration, or `--no-migration REASON` states in the release notes why it needs none. |

```mermaid
flowchart TD
    issues[GitHub issues] --> decision{Accepted?}
    decision -->|no| hold[Defer or close]
    decision -->|yes| local[Implement and verify locally]
    local --> publish{Local changes only?}
    publish -->|yes| stop[Keep changes local]
    publish -->|no| package[Check the release ZIP]
    package --> ready{Checks pass and approval covers preview?}
    ready -->|no| stop
    ready -->|yes| push[Push main and tag]
    push --> release[Publish ZIP and checksum]
    release --> close[Close fixed issues]
```
