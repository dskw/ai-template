---
name: overview
description: Lists open and draft milestones, their open and draft plans and the progress. Use it when the user asks for an overview of milestones or plans and the next action.
tier: light
---
# overview

## Procedure
1. Run `python -m tools.progress milestones` in the main repository. It prints the milestone list and the progress of the open milestone.
2. Show the whole output unchanged in one code block, so the bars keep their width.
3. Read the output of `python -m tools.progress status` in the main repository.
4. Check the status of an active plan in its worktree before you name its next step. Without an active plan, use the open features, bugs or close instructions. Without an open milestone, suggest the first draft or a new milestone.
5. Give the next action in one short sentence below the code block. Give priority to recovery, setup, a blocker or a pending close. Omit other status details.

Leave the action to the user.
