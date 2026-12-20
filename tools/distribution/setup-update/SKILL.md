---
name: setup-update
description: Compare the installation with the latest stable template release and upgrade the project on request. Preserve project bindings and extensions.
---
# setup-update

1. Read `tools/SETUP.md`. Run `python -m tools.setup_update check`. Stop if current.
2. Work in a clean main checkout. Run `python -m tools.progress status`. Wait for active plans to close unless the user approves an update of the milestone checkout.
3. Run `python -m tools.setup_update diff`. Use the same verified `--zip PATH` for preview and application. Use `--trust-preview` only on a trusted local ZIP to check generated changes. Follow the guide for local files and milestone branches.
4. Show the version, release notes, paths, local edits, removals, migrations, instruction steps and any binding changes the release requires. Stop on conflicts. Ask for approval of the exact update.
5. Run `python -m tools.setup_update apply` with the reviewed inputs. Use `project-update` separately for user decisions about bindings.
6. For a pending migration, read the `tools/migrations/X.Y.Z.md` that the tool names. Do each step whose condition holds. Run its verification.
7. Run `python -m tools.setup_update resolve`. Repeat step 6 until no migration is pending.
8. Verify the lock, commit and provider checks. Report any changed hooks to review in a new session. Never update plan worktrees.
