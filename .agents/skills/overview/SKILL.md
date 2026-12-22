---
name: overview
description: Lists open and draft milestones, active plans and progress. Use it when the user asks for an overview of milestones or plans and the next action.
tier: light
---
# overview

## Procedure
1. Run `python -m tools.progress milestones` in the main repository.
2. Show the output unchanged in one code block.
3. Read the output of `python -m tools.progress status` in the main repository.
4. Check the status of an active plan in its worktree before you name its next step. Without an active plan, use the open features, bugs or close instructions. Without an open milestone, suggest the first draft or a new milestone.
5. Give the next action in one short sentence below the list. Give priority to recovery, setup, a blocker or a pending close. Omit other status details.
6. Run `progress-show` in the main repository. End with its unchanged output in one code block.

Leave the action to the user.
