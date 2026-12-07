---
name: audit
description: Reviews each source file of the project with reviewer agents in batches, proves that a reviewer read each file whole, and ends in a milestone draft with one refactor feature or bug per problem group. Use it in the main repository when the user asks for an audit of the whole code.
---
# audit

The problem format and the audit review are in `docs/REVIEW.md`. The bindings of the audit are in `[audit]` of `tools/project.toml`.
An agent task holds the goal and only what the agent cannot read itself, with no implementation step and no test instruction. The rules are in `docs/DOCS_CONVENTIONS.md`, section Agent tasks.

## Procedure
1. Run `python -m tools.progress status`. Stop in the worktree of a plan.
2. Run `python -m tools.audit start`. It lists each source file in the audit folder. A second run continues the audit in progress. Run `start --new` only on a user request.
3. Run `python -m tools.audit next`. It prints the batch, its problems file, its files and the audit patterns. When it prints that no file is left, go to step 6.
4. Start one `reviewer` agent in a fresh context with the scope audit review and the output of step 3. Tell it whether the provider of the session has a read hook in `.agents/hooks.yaml`.
5. Repeat steps 3 and 4 for further batches. Agents of different batches can run at the same time. Each reviewer writes the problems file of its batch.
6. After each agent reported, run `python -m tools.audit check`. For each file that it names, run `python -m tools.audit next --missing` and step 4 again. A batch with a missing or broken problems file gets a new agent with the output of step 3 for that batch.
7. Continue only when `check` passes.
8. Read the problems files. Merge the problems with the same rule and the same cause into one problem, and name each location in its `Class`.
9. Group the problems by `Topic`. A group becomes one bug when its problems show a behavior that differs from the design or from a feature acceptance. Each other group becomes one feature of the type `refactor`.
10. Run `milestone-create` with the bugs and the refactor features as the request. Each feature and each bug names its problems with their locations, so that a later plan finds them.
11. Show the draft to the user with the count of files, problems and groups.

## Rules
- Never edit the list, a batch, a record or a problems file of the audit folder. The tool and the reviewers write them.
- Never record a read for a reviewer. Only the read hook or the reviewer records a file.
