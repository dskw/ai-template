---
name: setup-update
description: Compare the installation with the latest stable template release and upgrade the project on request. Preserve project bindings and extensions.
---
# setup-update

A normal session makes no update request. Update only on request of the user and only from files of a trusted release.

1. Read `tools/SETUP.md`. Run `python -m tools.setup_update check`. Stop if current.
2. Work in a clean main checkout. Run `python -m tools.progress status`. Wait for active plans to close unless the user approves an update of the milestone checkout.
3. Work on the main branch when no milestone runs. On the open milestone branch use `--allow-milestone` with explicit approval. Keep plan worktrees unchanged until their normal sync. Unrelated linked worktrees can keep local changes. Switch another checkout that shares the target branch to a different branch first.
4. Run `python -m tools.setup_update diff`. Use the same verified `--zip PATH` for preview and application. Add `--base PATH` offline. Use `--trust-preview` only on a trusted local ZIP to check generated changes.
5. The installed updater can refuse the lock schema or ask to close linked worktrees. Then extract the verified new ZIP into an empty folder outside the project. Run `diff` and `apply` from there with `--target PROJECT --zip ZIP` and absolute paths.
6. Show the version, release notes, paths, local edits, removals, migrations and instruction steps. Show changes of settings, permissions, hooks, MCP servers and bindings. Stop on conflicts. Ask for approval of the exact update.
7. Run `python -m tools.setup_update apply` with the reviewed inputs. For a conflict, compare all three copies, keep the project behavior in a separate reviewed change and preview again. Use `project-update` separately for user decisions about bindings.
8. For a pending migration, read the `tools/migrations/X.Y.Z.md` that the tool names. Do each step whose condition holds. Run its verification.
9. Run `python -m tools.setup_update resolve`. Repeat step 8 until no migration is pending.
10. Verify the lock, commit and provider checks. Report any changed hooks to review and restart the provider in a new session. Never update plan worktrees.
