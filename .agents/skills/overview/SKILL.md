---
name: overview
description: Lists open and draft milestones with their active plans. Use it when the user asks for an overview of milestones or plans and the next action.
tier: light
---
# overview

## Procedure
1. Run `python -m tools.progress milestones` in the main repository.
2. Show the output unchanged in one code block.
3. Read the output of `python -m tools.progress status` in the main repository.
4. Below the block, describe the next action in one or two sentences. Give priority to recovery or setup instructions.
5. For an active plan, check its status in its worktree before you name a step. Explain a block or a pending close when the status shows one.
6. Without an active plan, use the open features, bugs or close instructions from the status. Without an open milestone, suggest the first draft or a new milestone.

Leave the action to the user. For progress bars, use `progress-show`.
