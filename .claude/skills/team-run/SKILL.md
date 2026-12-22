---
name: team-run
description: Coordinates leads from the main repository for plans or work outside a plan. Use it only when the user invokes `/team-run` or clearly asks for team coordination in their own words.
---
# team-run

Check the user request before step 1. Without a request for team coordination, follow the normal workflow in each worktree. Provider support, free slots, plan creation, active plans and task size never trigger this skill.

The rules are in `docs/rulesets/SETUP_RULES.md`, section Delegation, D2551 to D2557. The main session orchestrates: it talks to the user and runs the state commands of the main repository. It writes no source and no test file.

## Procedure
1. Run `python -m tools.progress status` in the main repository. Run `python -m tools.routing capabilities --provider NAME --free-slots N`. Stop this skill when `teams` is false. One session per worktree runs the work then.
2. List only the work the user requested for the team. Include each selected plan with its worktree and each selected goal outside a plan. For such a goal, run `python -m tools.team open NAME` and take the printed worktree.
3. Divide the free slots. Each lead takes one slot, and the rest are the agents of the leads. Queue the work that gets no slot.
4. For each lead, run `python -m tools.routing request --agent lead` in its worktree. It selects `standard`. Add `--task architecture` only for a structural decision. Resolve each `blocked` condition first.
5. Start the leads together. The task of a lead holds its worktree and the plan folder or the goal. It also holds its tier, its number of agents and the marker of the request. Follow D2500 to D2506 and the title rule D2524.
6. When a lead ends with a question, ask the user in the chat and wait. Run the named command with the answer alone, as `cd <folder> && <command>` in the folder that the lead names. Run each step that the lead returns for the main repository there. Resume the lead with the answer and the output. Start a fresh lead for the worktree when the client cannot resume one.
7. When a lead ends with a launch that it needs, run the routing request in its worktree and start that agent. Give its report to the lead.
8. When a lead ends blocked, report the cause to the user with the options that the status of its worktree prints.
9. When a lead reports a plan as ready for the main repository, run the main repository part of `plan-close` for it. For work without a plan, run `python -m tools.team close NAME`. Run one merge at a time, and finish the close of a plan before the next merge. Give a conflict or a failed check to the lead of that worktree.
10. After each merge, run the status again. Start a lead for queued work and continue at step 3 until the team finishes the requested work.
11. Report each finished work with its merge, each open question and each queued work to the user.

## Rules
- A lead decides how to divide its work. The task of a lead holds no implementation step and no test instruction.
- Never read the code of a change to check a lead. A fresh `reviewer` of the lead checks it, and the gates of the plan decide.
- Drop work without a plan with `python -m tools.team drop NAME` only after the user agrees.
